"""
===========================================================================
프로젝트명 : 아이들을 위한 하루 10분 아침 어휘·영어 콘텐츠 자동화 파이프라인 (Claude 버전)
공동 제작  : 제이 삼촌 & 한별 선생님 (Official Trademark : One★_Js)
제작 철학  : 서로를 존중하는 따뜻한 마음으로, 아이들의 건강한 아침을 함께 만듭니다.
주요 기능  : 3대 경제지 RSS 수집 -> 중복 3% 이내 관리 -> Claude 10분 대본 & 10x10 PDF 생성
필수 설치  : pip install anthropic reportlab pydantic
===========================================================================
"""

import os
import sys
import re
import time
import html
import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import List
from pydantic import BaseModel, Field
import anthropic
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib import colors

if hasattr(sys.stdout, "reconfigure") and sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure") and sys.stderr is not None:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ==========================================
# 1. 기본 설정 (Claude API 키 및 브랜드 설정)
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 환경변수 ANTHROPIC_API_KEY가 없다면 아래 따옴표 안에 sk-ant-... 키를 직접 입력해 주세요.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "여기에_ANTHROPIC_API_KEY_입력")

# 기본 모델 및 혼잡 시 대체 모델 순서 (환경변수 CLAUDE_MODEL로 단독 지정 가능)
DEFAULT_MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]
MODEL_CANDIDATES = (
    [os.environ["CLAUDE_MODEL"]] if os.environ.get("CLAUDE_MODEL") else DEFAULT_MODELS
)

TRADEMARK = "One★_Js"
UNCLE_NAME = "제이 삼촌"
TEACHER_NAME = "한별 선생님"
WATERMARK_TEXT = f"서로를 존중하는 마음으로 함께 만드는 아침 | {TRADEMARK}"

OUTPUT_DIR = os.path.join(BASE_DIR, "output")
FONT_DIR = os.path.join(BASE_DIR, "fonts")
WORD_BANK_FILE = os.path.join(BASE_DIR, "word_bank.json")

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(FONT_DIR, exist_ok=True)

# 3대 경제지 RSS 주소
RSS_FEEDS = {
    "매일경제": "https://www.mk.co.kr/rss/30000001/",
    "한국경제": "https://www.hankyung.com/feed/all-news",
    "머니투데이": "https://rss.mt.co.kr/mt_news.xml",
}

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; RSSReader/1.0)",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}


# ==========================================
# 데이터 스키마 정의 (Claude Tool Use 구조화 출력용)
# ==========================================
class WordCard(BaseModel):
    no: int = Field(description="카드 번호 (1~10)")
    category: str = Field(
        description="분야 (예: 일상/경제, 공동사회, 도덕, 트렌드 - 가운뎃점 대신 슬래시 '/' 사용)"
    )
    korean: str = Field(description="국어 어휘")
    hanja_info: str = Field(
        description=(
            "한자어인 경우 각 글자의 정확한 훈음(뜻과 소리)과 대한민국 KS 표준 정자체 한자 표기 "
            "(예: '물건 물(物) · 값 가(價)', '살필 검(檢) · 조사할 사(査)' — 중국 간체/이체자 查·真·強·教 대신 정자체 査·眞·强·敎 사용). "
            "순우리말이면 '[순우리말]', 외래어면 '[외래어]'로 표기. 추측 금지, 표준국어대사전 기준 정확한 한자만 기재."
        )
    )
    meaning: str = Field(description="6세도 이해할 수 있는 쉬운 뜻풀이 (20자 이내)")
    english: str = Field(description="대응하는 영어 단어 (첫 글자 대문자)")
    pronunciation: str = Field(description="영어 단어의 쉬운 한글 발음")
    example_en: str = Field(description="짧고 쉬운 영어 예문 (45자 이내)")
    example_ko: str = Field(description="쉬운 한글 예문 해석 (25자 이내)")


class MorningContent(BaseModel):
    date: str = Field(description="오늘 날짜 (YYYY년 MM월 DD일)")
    cards: List[WordCard] = Field(description="먼저 확정할 총 10개의 어휘·한자·영어 낱말카드 목록")
    script: str = Field(
        description="위 cards의 어휘와 한자 훈음을 바탕으로 자연스럽게 작성한 유튜브 10분 대본 텍스트 (타임스탬프 및 문단 줄바꿈 포함)"
    )


# ==========================================
# 2. 어린이용 한글 폰트(주아체) + 한자 보조 폰트 자동 준비
# ==========================================
def setup_cute_font():
    font_path = os.path.join(FONT_DIR, "Jua-Regular.ttf")
    font_url = "https://raw.githubusercontent.com/google/fonts/main/ofl/jua/Jua-Regular.ttf"

    # 한자(漢字) 표기를 위한 맑은 고딕 볼드 + 확장 한자(CJK 2만자) 보조 폰트 등록
    hanja_font_path = "C:/Windows/Fonts/malgunbd.ttf"
    if not os.path.exists(hanja_font_path):
        hanja_font_path = "C:/Windows/Fonts/malgun.ttf"
    hanja_tt = TTFont("HanjaFont", hanja_font_path)
    pdfmetrics.registerFont(hanja_tt)

    cjk_fallback_path = "C:/Windows/Fonts/msyhbd.ttc"
    if os.path.exists(cjk_fallback_path):
        pdfmetrics.registerFont(TTFont("CjkFallbackFont", cjk_fallback_path, subfontIndex=0))
        fallback_font = "CjkFallbackFont"
    else:
        fallback_font = "HanjaFont"

    if not os.path.exists(font_path):
        print("   -> 귀여운 어린이용 폰트(배달의민족 주아체)를 다운로드 중입니다...")
        try:
            req = urllib.request.Request(font_url, headers=HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=15) as res, open(font_path, "wb") as f:
                f.write(res.read())
            print("   -> 폰트 다운로드 완료!")
        except Exception as e:
            print(f"   [안내] 폰트 다운로드 실패({e}). 윈도우 기본 폰트로 대체합니다.")
            pdfmetrics.registerFont(TTFont("CuteFont", "C:/Windows/Fonts/malgunbd.ttf"))
            pdfmetrics.registerFont(TTFont("BodyFont", "C:/Windows/Fonts/malgun.ttf"))
            return "CuteFont", "BodyFont", "HanjaFont", fallback_font, set(hanja_tt.face.charWidths.keys())

    pdfmetrics.registerFont(TTFont("CuteFont", font_path))
    return "CuteFont", "CuteFont", "HanjaFont", fallback_font, set(hanja_tt.face.charWidths.keys())


# ==========================================
# 3. 뉴스 헤드라인 수집 함수
# ==========================================
def fetch_headlines(max_per_source=10):
    headlines = []

    for source, url in RSS_FEEDS.items():
        try:
            req = urllib.request.Request(url, headers=HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=10) as response:
                xml_data = response.read()
                root = ET.fromstring(xml_data)
                items = root.findall(".//item")[:max_per_source]
                for item in items:
                    title_el = item.find("title")
                    if title_el is not None and title_el.text:
                        clean_title = html.unescape(title_el.text.strip())
                        headlines.append(f"[{source}] {clean_title}")
        except Exception as e:
            print(f"   [안내] {source} RSS를 불러오는 중 잠시 문제가 생겼습니다: {e}")
    return headlines


# ==========================================
# 4. 중복 단어(3% 이내) 관리 함수
# ==========================================
def load_word_bank():
    if os.path.exists(WORD_BANK_FILE):
        with open(WORD_BANK_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"korean": [], "english": []}


def save_word_bank(bank, new_cards):
    existing_eng_lower = {w.lower() for w in bank["english"]}
    for card in new_cards:
        if card["korean"] not in bank["korean"]:
            bank["korean"].append(card["korean"])
        if card["english"].lower() not in existing_eng_lower:
            bank["english"].append(card["english"])
            existing_eng_lower.add(card["english"].lower())
    with open(WORD_BANK_FILE, "w", encoding="utf-8") as f:
        json.dump(bank, f, ensure_ascii=False, indent=2)


# ==========================================
# 5. Claude AI 대본 및 10x10 낱말카드 데이터 생성
# ==========================================
def generate_content_with_claude(headlines, word_bank):
    if not ANTHROPIC_API_KEY or ANTHROPIC_API_KEY == "여기에_ANTHROPIC_API_KEY_입력":
        raise ValueError(
            "ANTHROPIC_API_KEY가 설정되지 않았습니다. 환경변수 ANTHROPIC_API_KEY를 설정하거나 코드 상단에 입력해 주세요."
        )

    today_str = datetime.now().strftime("%Y년 %m월 %d일")
    used_kor = ", ".join(word_bank["korean"][-300:]) or "없음"
    used_eng = ", ".join(word_bank["english"][-300:]) or "없음"

    system_prompt = (
        f"당신은 6세~19세 아이들을 위한 아침 10분 유튜브 콘텐츠 전문 작가입니다. "
        f"이 콘텐츠는 서로를 존중하며 아이들의 성장을 응원하는 {UNCLE_NAME}과 {TEACHER_NAME}({TRADEMARK})이 함께 진행합니다. "
        f"반드시 제공된 submit_morning_content 도구를 호출하여 정확한 구조화 데이터를 반환하세요."
    )

    user_prompt = f"""
오늘 날짜는 {today_str}입니다.

[수집된 최신 뉴스 헤드라인]
{chr(10).join(headlines)}

[필수 제작 규칙]
1. 위 헤드라인 중 [트렌드, 공동사회, 도덕, 일상] 주제로 아이들과 청소년 모두가 공감할 수 있는 뉴스 5개를 선정하세요.
2. 각 뉴스당 핵심 국어 어휘 2개와 그에 대응하는 영어 단어 2개(총 국어 10개, 영어 10개, cards 배열 총 10개)를 먼저 확정하세요.
   - 한자어라면 표준국어대사전 기준 정확한 대한민국 KS 정자체 한자와 훈음(예: 물건 물(物) · 값 가(價))을 표기하고, 대본에서도 한자의 속뜻을 아이들 눈높이로 다정하게 풀어 주세요.
   - 순우리말은 '[순우리말]', 외래어는 '[외래어]'로 정확히 구분해 표기하세요(추측성 한자 절대 금지).
3. 아래 '이미 사용한 단어'는 절대 중복 사용하지 마세요 (중복률 3% 이내 유지):
   - 사용한 국어: {used_kor}
   - 사용한 영어: {used_eng}
4. 진행자 호칭 및 말투: 본명은 절대 노출하지 말고 반드시 '{UNCLE_NAME}'과 '{TEACHER_NAME}' 두 진행자가 아침 식탁 옆에서 다정하고 존중하는 마음으로 대화하듯 편안하고 친근한 말투로 작성하세요.
5. 오프닝 첫 인사 필수 규칙: 반드시 {UNCLE_NAME}이 가장 먼저 오프닝 첫마디를 시작하며, "우리 왕자, 공주들 좋은 아침~ 오늘도 좋은 하루 만들기로 약속~" 멘트를 정확히 포함하세요.
6. 생소한 단어·배경지식 눈높이 설명 필수: 아이들 초점의 콘텐츠이므로 뉴스 속에 처음 듣거나 생소한 단어·전문 용어·배경 내용(예: 조갑흑색증, 특정 기관·행사명, 경제·과학 현상 등)이 나오면 그냥 넘어가지 말고, 핵심 낱말로 이어지기 전에 6세~초등학생도 쉽게 이해할 수 있도록 1~2문장으로 짧고 간단하게 먼저 풀어 설명해 주세요.
7. 클로징 멘트 필수 포함: "오늘의 미션 낱말카드로 내 머리속에 저장~"
8. 전체 대본 분량 및 줄바꿈: 천천히 읽었을 때 10분 내외(공백 포함 2,500~3,000자 이상 풍부한 예시와 대화체 스토리텔링)로 작성하고, 각 타임스탬프 구간([00:00], [01:30] 등)과 화자 대사마다 반드시 줄바꿈(\\n\\n)을 넣어 녹음할 때 읽기 편하게 구성하세요.
9. 초스피드 복습 코너 필수: 클로징 직전 구간에 cards에 선정한 10쌍의 '국어 어휘 - 영어 단어(발음)' 10개를 1번부터 10번까지 빠짐없이 모두 소리 내어 읽는 '10쌍 초스피드 복습 코너' 대사를 반드시 작성하세요.
"""

    tools = [
        {
            "name": "submit_morning_content",
            "description": "오늘의 10x10 낱말카드 10장 데이터와 유튜브 10분 전체 대본을 제출합니다.",
            "input_schema": MorningContent.model_json_schema(),
        }
    ]

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=120.0, max_retries=2)

    last_error = None
    for round_no in range(1, 4):
        for idx, model_id in enumerate(MODEL_CANDIDATES):
            try:
                print(f"   -> Claude [{model_id}] 모델로 원고 및 낱말카드 생성을 요청합니다... (시도 {round_no}/3)")
                response = client.messages.create(
                    model=model_id,
                    max_tokens=8192,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user_prompt}],
                    tools=tools,
                    tool_choice={"type": "tool", "name": "submit_morning_content"},
                )
                for block in response.content:
                    if getattr(block, "type", None) == "tool_use" and block.name == "submit_morning_content":
                        parsed = MorningContent.model_validate(block.input)
                        return parsed.model_dump()
                raise RuntimeError("Claude 응답에서 구조화된 submit_morning_content 데이터를 찾지 못했습니다.")
            except Exception as e:
                last_error = e
                next_info = (
                    f"대체 모델({MODEL_CANDIDATES[idx + 1]})로 자동 전환합니다."
                    if idx < len(MODEL_CANDIDATES) - 1
                    else "잠시 대기 후 재시도합니다."
                )
                print(f"   [안내] {model_id} 응답 오류/혼잡({type(e).__name__}) — {next_info}")
        if round_no < 3:
            time.sleep(10 * round_no)
    raise last_error


# ==========================================
# 6. A4 인쇄용 10x10 낱말카드 PDF 생성 (One★_Js & 한자 지원)
# ==========================================
def sanitize_for_jua_font(text: str) -> str:
    """주아체(Jua) 폰트에 글리프가 없는 가운뎃점(·) 등 특수기호를 깨짐 없는 기호로 치환합니다."""
    return (
        text.replace("·", "/")
        .replace("ㆍ", "/")
        .replace("•", "/")
        .replace("—", "-")
        .replace("–", "-")
    )


KR_HANJA_VARIANTS = str.maketrans({
    "查": "査",
    "真": "眞",
    "強": "强",
    "教": "敎",
    "研": "硏",
    "青": "靑",
    "清": "淸",
    "黒": "黑",
    "歩": "步",
    "毎": "每",
    "徳": "德",
    "産": "産",
})


def normalize_korean_hanja(text: str) -> str:
    """중국·일본 이체자를 한국 KS 표준 정자체 한자로 정규화합니다."""
    return text.translate(KR_HANJA_VARIANTS)


def draw_fitted_centred_string(c, font_name, base_size, min_size, max_width, x, y, text):
    """텍스트가 카드 폭을 넘지 않도록 글자 크기를 자동 조절하여 중앙 정렬 출력합니다."""
    if font_name == "CuteFont":
        text = sanitize_for_jua_font(text)
    size = base_size
    while size > min_size and pdfmetrics.stringWidth(text, font_name, size) > max_width:
        size -= 0.5
    c.setFont(font_name, size)
    c.drawCentredString(x, y, text)


def draw_hanja_centred_string(
    c, primary_font, fallback_font, primary_chars, base_size, min_size, max_width, center_x, y, text
):
    """한글 훈음은 맑은 고딕으로, KS 외 희귀 한자가 섞여도 확장 한자 폰트로 끊김 없이 중앙 출력합니다."""
    text = normalize_korean_hanja(text)
    segments = []
    for ch in text:
        f_use = primary_font if ord(ch) in primary_chars else fallback_font
        if segments and segments[-1][0] == f_use:
            segments[-1] = (f_use, segments[-1][1] + ch)
        else:
            segments.append((f_use, ch))

    size = base_size
    while size > min_size:
        total_w = sum(pdfmetrics.stringWidth(seg_txt, seg_f, size) for seg_f, seg_txt in segments)
        if total_w <= max_width:
            break
        size -= 0.5

    total_w = sum(pdfmetrics.stringWidth(seg_txt, seg_f, size) for seg_f, seg_txt in segments)
    cur_x = center_x - total_w / 2
    for seg_f, seg_txt in segments:
        c.setFont(seg_f, size)
        c.drawString(cur_x, y, seg_txt)
        cur_x += pdfmetrics.stringWidth(seg_txt, seg_f, size)


def create_flashcard_pdf(data, pdf_path):
    title_font, body_font, hanja_font, fallback_font, hanja_chars = setup_cute_font()

    c = canvas.Canvas(pdf_path, pagesize=A4)
    width, height = A4
    margin_x, margin_y = 30, 48
    card_w = (width - 2 * margin_x) / 2
    card_h = (height - 2 * margin_y - 30) / 5
    inner_max_w = card_w - 28

    cards = data["cards"][:10]
    date_str = data["date"]

    # --- 1페이지: 국어 어휘 10장 ---
    c.setFont(title_font, 16)
    c.setFillColor(colors.HexColor("#2B5B84"))
    c.drawCentredString(width / 2, height - 32, f"[{date_str}] 아침 10분 국어 어휘 낱말카드 (1/2)")

    for idx, card in enumerate(cards):
        col = idx % 2
        row = idx // 2
        x = margin_x + col * card_w
        y = height - margin_y - 30 - (row + 1) * card_h

        # 둥근 점선 테두리
        c.setDash(4, 3)
        c.setStrokeColor(colors.HexColor("#88AACC"))
        c.roundRect(x + 4, y + 4, card_w - 8, card_h - 8, 10)
        c.setDash()

        # 번호·분야 및 우측 상단 One★_Js 트레이드마크 스탬프
        c.setFillColor(colors.HexColor("#3B719F"))
        c.setFont(body_font, 10)
        cat_text = sanitize_for_jua_font(card["category"])
        c.drawString(x + 16, y + card_h - 24, f"No.{card['no']:02d}  |  {cat_text}")
        c.setFillColor(colors.HexColor("#9CB6D1"))
        c.setFont(body_font, 8.5)
        c.drawRightString(x + card_w - 16, y + card_h - 24, TRADEMARK)

        # 국어 어휘 (크고 귀엽게)
        c.setFillColor(colors.HexColor("#222222"))
        draw_fitted_centred_string(
            c, title_font, 26, 16, inner_max_w, x + card_w / 2, y + card_h / 2 + 13, card["korean"]
        )

        # 한자어 뜻풀이 (훈음) 또는 순우리말/외래어 표기
        hanja_text = card.get("hanja_info", "").strip()
        if hanja_text:
            if "순우리말" in hanja_text or "외래어" in hanja_text:
                c.setFillColor(colors.HexColor("#5B8C5A"))
            else:
                c.setFillColor(colors.HexColor("#3B719F"))
            draw_hanja_centred_string(
                c,
                hanja_font,
                fallback_font,
                hanja_chars,
                9.5,
                7.5,
                inner_max_w,
                x + card_w / 2,
                y + card_h / 2 - 10,
                hanja_text,
            )

        # 쉬운 뜻
        c.setFillColor(colors.HexColor("#555555"))
        draw_fitted_centred_string(
            c, body_font, 11, 8.5, inner_max_w, x + card_w / 2, y + 18, card["meaning"]
        )

    # 하단 존중·협업 워터마크 문구
    c.setFillColor(colors.HexColor("#888888"))
    c.setFont(body_font, 9)
    c.drawCentredString(width / 2, 20, WATERMARK_TEXT)
    c.showPage()

    # --- 2페이지: 영어 포인트 10장 ---
    c.setFont(title_font, 16)
    c.setFillColor(colors.HexColor("#D9534F"))
    c.drawCentredString(width / 2, height - 32, f"[{date_str}] 아침 10분 영어 포인트 낱말카드 (2/2)")

    for idx, card in enumerate(cards):
        col = idx % 2
        row = idx // 2
        x = margin_x + col * card_w
        y = height - margin_y - 30 - (row + 1) * card_h

        # 둥근 점선 테두리
        c.setDash(4, 3)
        c.setStrokeColor(colors.HexColor("#E69A98"))
        c.roundRect(x + 4, y + 4, card_w - 8, card_h - 8, 10)
        c.setDash()

        c.setFillColor(colors.HexColor("#D9534F"))
        c.setFont(body_font, 10)
        c.drawString(x + 16, y + card_h - 24, f"No.{card['no']:02d}  |  English Point")
        c.setFillColor(colors.HexColor("#E0A3A0"))
        c.setFont(body_font, 8.5)
        c.drawRightString(x + card_w - 16, y + card_h - 24, TRADEMARK)

        # 영어 단어 (첫 글자 대문자 정돈)
        eng_word = card["english"].strip()
        if eng_word:
            eng_word = eng_word[0].upper() + eng_word[1:]
        c.setFillColor(colors.HexColor("#222222"))
        draw_fitted_centred_string(
            c, title_font, 25, 15, inner_max_w, x + card_w / 2, y + card_h / 2 + 12, eng_word
        )

        # 발음
        c.setFillColor(colors.HexColor("#666666"))
        draw_fitted_centred_string(
            c, body_font, 12, 9, inner_max_w, x + card_w / 2, y + card_h / 2 - 8, f"[{card['pronunciation']}]"
        )

        # 예문 및 해석
        c.setFillColor(colors.HexColor("#333333"))
        draw_fitted_centred_string(
            c, body_font, 10, 7.5, inner_max_w, x + card_w / 2, y + 30, card["example_en"]
        )
        c.setFillColor(colors.HexColor("#555555"))
        draw_fitted_centred_string(
            c, body_font, 9.5, 7.5, inner_max_w, x + card_w / 2, y + 15, card["example_ko"]
        )

    # 하단 존중·협업 워터마크 문구
    c.setFillColor(colors.HexColor("#888888"))
    c.setFont(body_font, 9)
    c.drawCentredString(width / 2, 20, WATERMARK_TEXT)
    c.save()


# ==========================================
# 7. 메인 실행부
# ==========================================
def main():
    today_file = datetime.now().strftime("%Y%m%d")
    print("=" * 60)
    print(f"✨ {UNCLE_NAME}과 {TEACHER_NAME}({TRADEMARK})의 따뜻한 협업으로 오늘의 콘텐츠 제작을 시작합니다. [Claude Engine]")
    print("=" * 60)

    print("1. 3대 경제지(매경, 한경, 머니투데이) 최신 헤드라인을 정성껏 모으고 있습니다...")
    headlines = fetch_headlines()
    print(f"   -> 총 {len(headlines)}개의 소중한 뉴스를 수집했습니다.")

    print("2. 그동안 쌓아온 단어장(중복 방지 기록)을 확인하고 있습니다...")
    word_bank = load_word_bank()

    print("3. Claude AI로 아이들을 위한 10분 대본과 10x10 낱말카드를 작성하고 있습니다...")
    result = generate_content_with_claude(headlines, word_bank)

    # 대본 텍스트 파일 저장 (타임스탬프 기준 문단 줄바꿈 정리 및 표준 한자 정규화)
    script_text = normalize_korean_hanja(
        re.sub(r"(?<!^)(?<!\n)\s*(\[\d{2}:\d{2}\])", r"\n\n\1", result["script"].strip())
    )
    script_path = os.path.join(OUTPUT_DIR, f"{today_file}_youtube_script.txt")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script_text + "\n")

    # 원본 데이터 JSON 백업 저장
    json_path = os.path.join(OUTPUT_DIR, f"{today_file}_content.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    # 낱말카드 PDF 저장 (기존 PDF가 열려 있어 잠겨 있을 경우 새 번호로 안전 저장)
    pdf_path = os.path.join(OUTPUT_DIR, f"{today_file}_wordcards_10x10.pdf")
    try:
        create_flashcard_pdf(result, pdf_path)
    except PermissionError:
        ver = 2
        while True:
            alt_path = os.path.join(OUTPUT_DIR, f"{today_file}_wordcards_10x10_v{ver}.pdf")
            try:
                create_flashcard_pdf(result, alt_path)
                pdf_path = alt_path
                break
            except PermissionError:
                ver += 1

    # 단어장 업데이트
    save_word_bank(word_bank, result["cards"])

    # 타자연습 날짜별 누적 데이터 자동 갱신
    try:
        from sync_typing_data import sync_typing_archive

        typing_js_path = sync_typing_archive()
    except Exception as e:
        typing_js_path = f"동기화 생략 ({e})"

    print("\n🌿 모든 작업이 성공적으로 마무리되었습니다!")
    print(f" - 유튜브 대본 : {script_path}")
    print(f" - 낱말카드 PDF: {pdf_path}")
    print(f" - 타자 데이터 : {typing_js_path}")
    print(f" - 누적 어휘   : 총 {len(word_bank['korean'])}쌍")
    print("=" * 60)
    print(f"{UNCLE_NAME}, {TEACHER_NAME} 오늘도 서로를 응원하며 멋지고 행복한 하루 보내세요!")
    print("=" * 60)


if __name__ == "__main__":
    main()
