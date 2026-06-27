import os
import requests
from dotenv import load_dotenv


load_dotenv()

API_KEY = os.getenv("SEOUL_API_KEY")

SERVICE = "TimeAverageCityAir"
TYPE = "json"
START_INDEX = 1
END_INDEX = 100

# 테스트용 측정일시
# 형식: YYYYMMDDHHMM
MSRMT_DT = "202606221900"


url = (
    f"http://openapi.seoul.go.kr:8088/"
    f"{API_KEY}/{TYPE}/{SERVICE}/{START_INDEX}/{END_INDEX}/{MSRMT_DT}/"
)

print("요청 URL:")
print(url)

response = requests.get(url)
response.raise_for_status()

data = response.json()

print("응답 확인:")
print(data)

rows = data.get(SERVICE, {}).get("row", [])

print("row 개수:", len(rows))

if rows:
    print("첫 번째 데이터:")
    print(rows[0])
