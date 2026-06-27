from pathlib import Path
import pandas as pd


RAW_DIR = Path("data/raw")


def read_csv_safely(file_path: Path):
    encodings = ["utf-8-sig", "cp949", "euc-kr"]

    for enc in encodings:
        try:
            return pd.read_csv(file_path, encoding=enc), enc
        except UnicodeDecodeError:
            continue

    raise ValueError(f"인코딩 실패: {file_path}")


csv_files = list(RAW_DIR.glob("*.csv"))

print("CSV 파일 목록:")
for file in csv_files:
    print("-", file)

if not csv_files:
    print("data/raw 폴더에 csv 파일이 없습니다.")
    exit()

target_file = csv_files[0]

df, encoding = read_csv_safely(target_file)

print("\n읽은 파일:", target_file)
print("인코딩:", encoding)
print("\n컬럼 목록:")
print(df.columns.tolist())

print("\n상위 5행:")
print(df.head())
