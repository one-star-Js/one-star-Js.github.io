"""
One★_Js 타자연습용 날짜별 누적 데이터 자동 동기화 모듈
- output 폴더 내의 모든 YYYYMMDD_content.json 파일을 읽어
  타자연습 웹앱에서 서버 없이 바로 불러올 수 있는 output/typing_data.js 파일로 자동 누적 갱신합니다.
- 매일 아침 06시 자동화 파이프라인이 끝날 때마다 자동 호출됩니다.
"""

import os
import glob
import json
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")


def sync_typing_archive() -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    json_files = sorted(glob.glob(os.path.join(OUTPUT_DIR, "*_content.json")))

    days = []
    seen_dates = set()

    for path in json_files:
        fname = os.path.basename(path)
        date_id = fname.split("_")[0]
        if not (len(date_id) == 8 and date_id.isdigit()):
            continue
        if date_id in seen_dates:
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            cards = raw.get("cards", [])
            if not cards:
                continue

            clean_cards = []
            for idx, c in enumerate(cards, start=1):
                eng = str(c.get("english", "")).strip()
                if eng:
                    eng = eng[0].upper() + eng[1:]
                clean_cards.append(
                    {
                        "no": int(c.get("no", idx)),
                        "category": str(c.get("category", "일상")).strip(),
                        "korean": str(c.get("korean", "")).strip(),
                        "hanja_info": str(c.get("hanja_info", "")).strip(),
                        "meaning": str(c.get("meaning", "")).strip(),
                        "english": eng,
                        "pronunciation": str(c.get("pronunciation", "")).strip(),
                        "example_en": str(c.get("example_en", "")).strip(),
                        "example_ko": str(c.get("example_ko", "")).strip(),
                    }
                )

            pdf_candidate_1 = f"output/{date_id}_wordcards_10x10_OneStar_Js.pdf"
            pdf_candidate_2 = f"output/{date_id}_wordcards_10x10.pdf"
            pdf_rel = (
                pdf_candidate_1
                if os.path.exists(os.path.join(BASE_DIR, pdf_candidate_1))
                else pdf_candidate_2
            )
            script_rel = f"output/{date_id}_youtube_script.txt"

            days.append(
                {
                    "id": date_id,
                    "date": raw.get(
                        "date", f"{date_id[:4]}년 {date_id[4:6]}월 {date_id[6:8]}일"
                    ),
                    "pdf_path": pdf_rel,
                    "script_path": script_rel,
                    "cards": clean_cards,
                }
            )
            seen_dates.add(date_id)
        except Exception as e:
            print(f"   [안내] {fname} 동기화 건너뜀: {e}")

    # 최신 날짜가 맨 위로 오도록 내림차순 정렬
    days.sort(key=lambda d: d["id"], reverse=True)

    payload = {
        "trademark": "One★_Js",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_days": len(days),
        "total_words": sum(len(d["cards"]) for d in days),
        "days": days,
    }

    out_js_path = os.path.join(OUTPUT_DIR, "typing_data.js")
    js_content = (
        "// One★_Js 아침 10분 타자연습 자동 생성 누적 데이터 (수동 편집 불필요)\n"
        "window.ONESTAR_TYPING_ARCHIVE = "
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + ";\n"
    )
    with open(out_js_path, "w", encoding="utf-8") as f:
        f.write(js_content)

    # 웹 배포(아이맥 Safari/Chrome 캐시 방지 실시간 조회)용 JSON 파일 동시 저장
    out_json_path = os.path.join(OUTPUT_DIR, "typing_archive.json")
    with open(out_json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    return out_js_path


if __name__ == "__main__":
    p = sync_typing_archive()
    print(f"타자연습 누적 데이터 동기화 완료: {p}")
