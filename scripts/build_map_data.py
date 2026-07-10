"""서울 25개 자치구 경계 + 한강 GeoJSON을 SVG path 좌표로 변환해
web/static/js/seoul-map-data.js 를 생성한다.

원본 데이터 출처:
- 자치구 경계: southkorea/seoul-maps (KOSTAT 2013 행정경계, 단순화본)
- 한강 수계: OpenStreetmap Overpass API (natural=water, name=한강)

원본 GeoJSON을 갱신하지 않는 한 이 스크립트를 다시 실행할 필요는 없다.
"""

import json
import math
from pathlib import Path

from shapely.geometry import shape, mapping
from shapely.ops import unary_union

GEO_DIR = Path(__file__).parent / "geo_data"
DISTRICTS_SRC = GEO_DIR / "seoul_districts.geo.json"
RIVER_SRC = GEO_DIR / "hangang.geo.json"
OUT_PATH = Path(__file__).parent.parent / "web" / "static" / "js" / "seoul-map-data.js"

TARGET_WIDTH = 640

# 자치구 경계(2013 KOSTAT)와 한강 수계(OSM)는 출처가 달라 경계가 완벽히
# 일치하지 않는다. 한강 폴리곤을 살짝 바깥으로 부풀려서(노들섬 같은 작은
# 굴곡을 흡수) 자치구를 자르고, "자르는 데 쓴 도형"과 "화면에 그리는
# 도형"을 동일하게 맞춰야 자치구 경계와 한강 사이에 틈이나 겹침이
# 생기지 않는다.
RIVER_BUFFER_DEG = 0.0008
RIVER_SIMPLIFY_EPSILON = 0.00004

# 자치구를 자르고 남은 조각 중, 전체 면적 대비 이 비율보다 작은 조각은
# 데이터 오차로 생기는 잔여 부스러기로 보고 버린다.
MIN_PART_AREA_RATIO = 0.01


def load_geojson(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def all_points(geoms):
    pts = []
    for geom in geoms:
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        for poly in polys:
            for ring in poly:
                pts.extend(ring)
    return pts


def build():
    districts = load_geojson(DISTRICTS_SRC)
    river = load_geojson(RIVER_SRC)

    district_geoms = [f["geometry"] for f in districts["features"]]
    river_geoms = [f["geometry"] for f in river["features"]]

    pts = all_points(district_geoms)
    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)

    pad_lon = (max_lon - min_lon) * 0.04
    pad_lat = (max_lat - min_lat) * 0.04
    min_lon -= pad_lon
    max_lon += pad_lon
    min_lat -= pad_lat
    max_lat += pad_lat

    mean_lat_rad = math.radians((min_lat + max_lat) / 2)
    lon_scale = math.cos(mean_lat_rad)

    geo_width = (max_lon - min_lon) * lon_scale
    geo_height = max_lat - min_lat

    width = TARGET_WIDTH
    height = width * geo_height / geo_width
    px_per_unit = width / geo_width

    def project(lon, lat):
        x = (lon - min_lon) * lon_scale * px_per_unit
        y = height - (lat - min_lat) * px_per_unit
        return round(x, 2), round(y, 2)

    def ring_to_path(ring):
        projected = [project(lon, lat) for lon, lat in ring]
        return "M" + " L".join(f"{x},{y}" for x, y in projected) + " Z"

    def geom_to_path(geom):
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        parts = []
        for poly in polys:
            for ring in poly:
                parts.append(ring_to_path(ring))
        return " ".join(parts)

    def drop_tiny_parts(geom):
        if not hasattr(geom, "geoms"):
            return geom
        total_area = geom.area
        kept = [g for g in geom.geoms if g.area >= total_area * MIN_PART_AREA_RATIO]
        if not kept:
            kept = list(geom.geoms)
        return unary_union(kept) if len(kept) > 1 else kept[0]

    # 클리핑과 렌더링에 동일한 한강 도형을 사용해야 자치구 경계와
    # 강 사이에 어긋남(틈/겹침)이 생기지 않는다.
    river_raw = unary_union([shape(geom).buffer(0) for geom in river_geoms])
    river_shape = river_raw.buffer(RIVER_BUFFER_DEG).simplify(
        RIVER_SIMPLIFY_EPSILON, preserve_topology=True
    )

    # 화면에 그리는 한강은 서울 경계 부근까지만 잘라낸다. OSM 한강 데이터가
    # 서울 밖(김포·구리 방향)까지 이어져 있어 그대로 그리면 지도 밖으로
    # 길게 뻗어 나가고, 경계에서 정확히 자르면 강이 뚝 끊긴 느낌이 들어
    # 양쪽으로 조금씩(약 1.3km) 이어지게 여유를 준다.
    RIVER_OVERHANG_DEG = 0.012
    seoul_union = unary_union(
        [shape(f["geometry"]).buffer(0) for f in districts["features"]]
    )
    river_display = river_shape.intersection(seoul_union.buffer(RIVER_OVERHANG_DEG))

    district_out = []
    for f in districts["features"]:
        name = f["properties"]["name"]
        district_shape = shape(f["geometry"]).buffer(0)
        clipped = district_shape.difference(river_shape)
        if clipped.is_empty:
            clipped = district_shape
        clipped = drop_tiny_parts(clipped)

        path = geom_to_path(mapping(clipped))

        label_point = clipped.representative_point()
        cx, cy = project(label_point.x, label_point.y)
        district_out.append({"name": name, "path": path, "cx": cx, "cy": cy})

    river_path = geom_to_path(mapping(river_display))

    data = {
        "viewBox": f"0 0 {round(width, 1)} {round(height, 1)}",
        "width": round(width, 1),
        "height": round(height, 1),
        "river": river_path,
        "districts": district_out,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write("const SEOUL_MAP_DATA = ")
        json.dump(data, f, ensure_ascii=False)
        f.write(";\n")

    print(f"generated {OUT_PATH} ({len(district_out)} districts)")


if __name__ == "__main__":
    build()
