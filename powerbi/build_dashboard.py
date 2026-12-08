# -*- coding: utf-8 -*-
"""
Build the 7-Page Vietnam Tourism Intelligence Platform (Power BI PBIP / PBIR + TMDL)
Clean Minimalist Executive Edition (1280 x 720 native 16:9 HD — Large Crisp Text, No Sidebar, Cohesive Palette):
  01. Tổng quan Quốc gia
  02. Phân tích Tỉnh thành
  03. Hồ sơ Điểm đến 360°
  04. Uy tín & Cảm xúc
  05. Truyền thông Đa kênh
  06. Thời tiết & Mùa vụ
  07. Tăng trưởng & Cơ hội
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid

ROOT = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.join(ROOT, "Vietnam_Tourism_Lakehouse.Report")
MODEL = os.path.join(ROOT, "Vietnam_Tourism_Lakehouse.SemanticModel")
PAGES_DIR = os.path.join(REPORT, "definition", "pages")
RES_DIR = os.path.join(REPORT, "StaticResources", "RegisteredResources")
BG_SRC = os.path.join(ROOT, "assets", "bg_src")
EDGE = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    if os.path.exists(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    else r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
)
VC_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.14.0/schema.json"

OBT = "gold_obt_place_360_profile"
PROV = "gold_fct_province_tourism_summary"
CAT = "gold_fct_category_tourism_summary"
YT = "gold_fct_youtube_video_performance"
TIKTOK = "gold_fct_tiktok_video_performance"
MON = "gold_fct_place_monthly_growth"
SEAS = "gold_fct_place_seasonality"
SNAP = "gold_fct_place_snapshot_trajectory"
ALL_GOLD_TABLES = [OBT, PROV, CAT, YT, TIKTOK, MON, SEAS, SNAP]

# ----------------------------------------------------------------------------
# 1. RESTRAINED EXECUTIVE COLOR SYSTEM (Calm, Cohesive — No AI Rainbow)
# ----------------------------------------------------------------------------
INK_900 = "#0F172A"      # Primary Ink (Titles, KPI numbers)
INK_700 = "#334155"      # Axis & Table primary text
INK_500 = "#64748B"      # Muted subtitles & secondary labels
BORDER = "#DCE3EC"       # Crisp hairline card border
CANVAS_BG = "#F3F6FA"    # Calm architectural light gray-blue
SURFACE_ALT = "#F8FAFC"  # Subtle header/table stripe

# Cohesive Executive Data Palette (Navy / Cobalt / Deep Teal / Cool Slate + Semantic Alerts)
NAVY_BLUE = "#1E3A8A"    # Deep Executive Navy
COBALT = "#1D4ED8"       # Primary Data Blue
STEEL = "#3B82F6"        # Mid Data Blue
TEAL = "#0F766E"         # Deep Editorial Teal
TEAL_MID = "#0D9488"     # Clean Accent Teal
SLATE_DATA = "#64748B"   # Neutral comparison slate
AMBER = "#D97706"        # Semantic Neutral / Caution ONLY
CRIMSON = "#DC2626"      # Semantic Negative / Alert ONLY

# ----------------------------------------------------------------------------
# 2. NATIVE 1280 x 720 (16:9 HD) FULL-WIDTH LAYOUT — NO SIDEBAR, LARGE TEXT
# ----------------------------------------------------------------------------
PAGE_W, PAGE_H = 1280, 720
MARGIN_X = 20
CONTENT_W = PAGE_W - 2 * MARGIN_X  # 1240px (x: 20 .. 1260)

HDR_Y, HDR_H = 12, 58   # y: 12 .. 70
KPI_Y, KPI_H = 80, 76   # y: 80 .. 156

# 3 Uniform Dropdown Slicers inside Header (relative to x=20, width=1240)
# 598 + 202 = 800 | 810 + 202 = 1012 | 1022 + 206 = 1228 (12px right margin)
SLOTS_STD = [
    (598, "Tỉnh / Thành phố", OBT, "province_name", 202),
    (810, "Nhóm loại hình", OBT, "primary_category_group_vi", 202),
    (1022, "Phân khúc phát triển", OBT, "place_development_stage_vi", 206),
]
SLOTS_SOCIAL = [
    (598, "Tỉnh / Thành phố", OBT, "province_name", 202),
    (810, "Nhóm loại hình", OBT, "primary_category_group_vi", 202),
    (1022, "Mức độ lan tỏa TikTok", TIKTOK, "viral_tier_vi", 206),
]
SLOTS_SEASON = [
    (598, "Tỉnh / Thành phố", OBT, "province_name", 202),
    (810, "Nhóm loại hình", OBT, "primary_category_group_vi", 202),
    (1022, "Tháng trong năm", SEAS, "month_label_vi", 206),
]
SLOTS_GROWTH = [
    (598, "Tỉnh / Thành phố", OBT, "province_name", 202),
    (810, "Nhóm loại hình", OBT, "primary_category_group_vi", 202),
    (1022, "Năm quan sát", MON, "activity_year", 206),
]


def kpi_geometry(n_kpis):
    gap = 14 if n_kpis <= 4 else 12
    total_gap = gap * (n_kpis - 1)
    w = (CONTENT_W - total_gap) // n_kpis
    xs = [MARGIN_X + i * (w + gap) for i in range(n_kpis)]
    last_w = (MARGIN_X + CONTENT_W) - xs[-1]
    ws = [w] * (n_kpis - 1) + [last_w]
    return xs, ws


# Main Grid: y = 168 .. 704 (total height = 536px)
# Top Row: y=168, h=261 (ends 429) | Gap=14 | Bottom Row: y=443, h=261 (ends 704)
# Full Height: y=168, h=536 (ends 704)
# Horizontal (x=20..1260, w=1240, gap=14):
#   2-col (50/50): (20, 613) + (647, 613)
#   3-col (33/33/33): (20, 404) + (438, 404) + (856, 404)
#   58/42 split: (20, 716) + (750, 510)
PAGES = [
    {
        "id": "3b4dcee187a4889c3414",
        "name": "01 Tổng quan",
        "no": "01",
        "title": "Tổng quan Du lịch Quốc gia",
        "sub": "34 tỉnh thành · 7.155 điểm đến · Tổng hợp đánh giá & truyền thông số",
        "slots": SLOTS_STD,
        "kpis": [
            ("Tổng điểm đến", OBT, "Total Places", 1),
            ("Tỉnh / Thành phố", PROV, "Province Count", 1),
            ("Điểm đánh giá gia quyền", OBT, "Weighted Rating", 1),
            ("Lượt xem YouTube", OBT, "Total YouTube Views", 0),
            ("Lượt xem TikTok", OBT, "Total TikTok Views OBT", 0),
        ],
        "panels": [
            ("A", 20, 168, 404, 261, "Quy mô điểm đến theo tỉnh/thành", "Top địa phương dẫn đầu số lượng điểm đến"),
            ("B", 438, 168, 404, 261, "Cơ cấu phân khúc phát triển", "Phân bổ theo 6 giai đoạn phát triển"),
            ("C", 856, 168, 404, 261, "Tỷ trọng nhóm loại hình du lịch", "Cơ cấu 6 nhóm tài nguyên du lịch chính"),
            ("D", 20, 443, 1240, 261, "Bảng xếp hạng điểm đến tiêu biểu toàn quốc", "Xếp hạng tổng hợp theo mức độ phổ biến, chất lượng đánh giá và sức hút đa kênh"),
        ],
    },
    {
        "id": "page_province_intel_2026",
        "name": "02 Tỉnh thành",
        "no": "02",
        "title": "Phân tích Năng lực 34 Tỉnh thành",
        "sub": "So sánh chất lượng trải nghiệm, quy mô đánh giá và độ phủ truyền thông địa phương",
        "slots": SLOTS_STD,
        "kpis": [
            ("Tỉnh / Thành phố", PROV, "Province Count", 1),
            ("Điểm đến có tương tác", PROV, "Province Active Places", 1),
            ("Điểm đến dẫn đầu (Hotspots)", PROV, "Province Hotspots", 1),
            ("Ngôi sao đang lên (Rising)", PROV, "Province Rising Stars", 1),
        ],
        "panels": [
            ("A", 20, 168, 613, 536, "Tương quan chất lượng & quy mô đánh giá 34 tỉnh/thành", "Trục X: Điểm đánh giá gia quyền · Trục Y: Tổng lượt đánh giá · Bóng: Số điểm đến"),
            ("B", 647, 168, 613, 261, "Độ phủ truyền thông YouTube theo tỉnh/thành", "Tổng lượt xem video du lịch tích lũy của từng địa phương"),
            ("C", 647, 443, 613, 261, "Bảng xếp hạng năng lực du lịch cấp tỉnh", "Thứ hạng quốc gia, cảm xúc du khách và địa danh đầu tàu mỗi tỉnh"),
        ],
    },
    {
        "id": "055bf5eca9e9dca463da",
        "name": "03 Điểm đến 360°",
        "no": "03",
        "title": "Hồ sơ & Định vị Điểm đến 360°",
        "sub": "Định vị uy tín thực tế trên Google Maps với độ phủ mạng xã hội YouTube & TikTok",
        "slots": SLOTS_STD,
        "kpis": [
            ("Điểm đến dẫn đầu", OBT, "Leading Hotspots", 1),
            ("Ngôi sao đang lên", OBT, "Rising StarsCount", 1),
            ("Ngọc ẩn chất lượng cao", OBT, "Hidden Gems", 1),
            ("Điểm cảm xúc ròng TB", OBT, "Net Sentiment", 1),
        ],
        "panels": [
            ("A", 20, 168, 716, 536, "Ma trận định vị độ phủ truyền thông & chất lượng", "Trục X: log₁₀(Lượt xem) · Trục Y: Điểm Google Maps (1–5★) · Bóng: Số lượng review"),
            ("B", 750, 168, 510, 261, "Vị thế truyền thông đa nền tảng", "Tương quan hiện diện giữa YouTube và TikTok"),
            ("C", 750, 443, 510, 261, "Hồ sơ chi tiết từng địa điểm", "Tra cứu điểm số, cảm xúc, lượt xem và lượt lưu video"),
        ],
    },
    {
        "id": "page_reputation_2026",
        "name": "04 Uy tín & Cảm xúc",
        "no": "04",
        "title": "Uy tín Điểm đến & Cảm xúc Du khách",
        "sub": "Phân tích cơ cấu điểm 1★–5★, sắc thái phản hồi và nhận diện rủi ro giảm chất lượng",
        "slots": SLOTS_STD,
        "kpis": [
            ("Điểm đánh giá gia quyền", OBT, "Weighted Rating", 1),
            ("Điểm cảm xúc ròng (/100)", OBT, "Net Sentiment", 1),
            ("Đánh giá 90 ngày gần nhất", OBT, "Reviews 90d", 0),
            ("Địa điểm có xu hướng giảm điểm", OBT, "Declining Rating Places", 1),
        ],
        "panels": [
            ("A", 20, 168, 613, 261, "Tỷ lệ đánh giá 1★ – 5★ theo nhóm loại hình", "Cơ cấu mức độ hài lòng từ 5 sao (tích cực) đến 1 sao (tiêu cực)"),
            ("B", 647, 168, 613, 261, "Chất lượng trải nghiệm theo 19 danh mục chi tiết", "Điểm đánh giá trung bình gia quyền của từng loại hình"),
            ("C", 20, 443, 613, 261, "Diễn biến cảm xúc đánh giá qua các năm", "Số lượng đánh giá Tích cực · Trung lập · Tiêu cực theo năm"),
            ("D", 647, 443, 613, 261, "Giám sát biến động điểm số tại điểm đến", "Theo dõi độ lệch rating qua các đợt thu thập và trạng thái chất lượng"),
        ],
    },
    {
        "id": "page_social_buzz_2026",
        "name": "05 Mạng xã hội",
        "no": "05",
        "title": "Truyền thông Đa kênh: YouTube & TikTok",
        "sub": "Đối sánh nội dung khám phá chuyên sâu (YouTube) và lan truyền ngắn tạo ý định đi (TikTok)",
        "slots": SLOTS_SOCIAL,
        "kpis": [
            ("Video YouTube", YT, "Video Count", 0),
            ("Lượt xem YouTube", YT, "Video Views", 0),
            ("Video TikTok (Top 100)", TIKTOK, "TikTok Video Count", 1),
            ("Lượt xem TikTok", TIKTOK, "TikTok Views", 0),
            ("Lượt lưu TikTok (Saves)", TIKTOK, "TikTok Collects", 0),
        ],
        "panels": [
            ("A", 20, 168, 404, 261, "Lượt xem theo mức độ viral TikTok", "Phân bổ lượt xem qua 4 nhóm lan tỏa"),
            ("B", 438, 168, 404, 261, "Top điểm đến được lưu nhiều nhất", "Xếp hạng theo tổng lượt lưu (Collects) trên TikTok"),
            ("C", 856, 168, 404, 261, "Top kênh YouTube theo lượt xem", "Các kênh sáng tạo thu hút nhiều người xem nhất"),
            ("D", 20, 443, 613, 261, "Hiệu suất video TikTok & tỷ lệ lưu (Save %)", "Đo lường khả năng chuyển đổi từ lượt xem sang lưu địa điểm"),
            ("E", 647, 443, 613, 261, "Hiệu suất vlog du lịch YouTube tiêu biểu", "Các video review dài có lượt xem và bình luận dẫn đầu"),
        ],
    },
    {
        "id": "page_weather_season_2026",
        "name": "06 Thời tiết & Mùa vụ",
        "no": "06",
        "title": "Khí hậu & Mùa vụ Du lịch 12 Tháng",
        "sub": "Đặc trưng vi khí hậu lưới tọa độ 0.5° kết hợp mật độ khách thực tế để tìm thời điểm vàng",
        "slots": SLOTS_SEASON,
        "kpis": [
            ("Điểm thuận lợi thời tiết (/100)", SEAS, "Avg Weather Score", 1),
            ("Nhiệt độ trung bình (°C)", SEAS, "Avg Temp C", 1),
            ("Lượng mưa trung bình (mm)", SEAS, "Avg Precipitation mm", 1),
            ("Cơ hội Đẹp & Ít đông khách", SEAS, "Ideal Low Crowd Opportunities", 0),
        ],
        "panels": [
            ("A", 20, 168, 716, 261, "Nhịp độ du khách & điểm thời tiết theo 12 tháng", "Cột: Lượng đánh giá theo tháng · Đường: Điểm thuận lợi thời tiết (0–100)"),
            ("B", 750, 168, 510, 261, "Cơ cấu nhóm khuyến nghị mùa vụ", "Phân loại 85.860 tổ hợp (điểm đến × tháng trong năm)"),
            ("C", 20, 443, 613, 261, "Điều kiện thời tiết & tỷ trọng khách theo tỉnh", "Trục X: Điểm thời tiết · Trục Y: Tỷ trọng khách trung bình tháng (%)"),
            ("D", 647, 443, 613, 261, "Gợi ý thời điểm tham quan lý tưởng", "Chi tiết nhiệt độ, lượng mưa và khuyến nghị mùa đi chơi cho từng địa điểm"),
        ],
    },
    {
        "id": "page_growth_season_2026",
        "name": "07 Tăng trưởng & Cơ hội",
        "no": "07",
        "title": "Động lực Tăng trưởng & Cơ hội Phát triển",
        "sub": "Theo dõi tốc độ phát sinh đánh giá mới, đà tăng trưởng 90 ngày và điểm đến tiềm năng",
        "slots": SLOTS_GROWTH,
        "kpis": [
            ("Ngôi sao đang lên (Rising)", OBT, "Rising StarsCount", 1),
            ("Đánh giá mới theo kỳ", MON, "New Reviews", 0),
            ("Tốc độ tăng review / ngày", SNAP, "Avg Review Velocity", 1),
            ("Địa điểm hạ nhiệt / rủi ro", OBT, "Cooling At RiskCount", 1),
        ],
        "panels": [
            ("A", 20, 168, 716, 261, "Lượng đánh giá mới & điểm trung bình qua các năm", "Cột: Số lượng review phát sinh · Đường: Điểm đánh giá trung bình"),
            ("B", 750, 168, 510, 261, "Ma trận cơ hội (Độ phủ vs Đà tăng 90 ngày)", "Trục X: log₁₀(Lượt xem) · Trục Y: Tăng trưởng đánh giá 90 ngày (%)"),
            ("C", 20, 443, 613, 261, "Vận tốc tăng trưởng qua các đợt thu thập", "Biến động số lượng đánh giá và lượt xem trung bình mỗi ngày"),
            ("D", 647, 443, 613, 261, "Danh sách điểm đến có đà tăng trưởng nổi bật", "Các địa điểm có tốc độ tăng phản hồi và lượt lưu TikTok cao nhất"),
        ],
    },
]

# ----------------------------------------------------------------------------
# 3. CLEAN MINIMALIST 3X HIDPI BACKGROUND RENDERER (NO SIDEBAR, NO CLUTTER)
# ----------------------------------------------------------------------------
BG_CSS = f"""
*{{margin:0;padding:0;box-sizing:border-box;font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,sans-serif;
 -webkit-font-smoothing:antialiased;text-rendering:geometricPrecision}}
body{{width:{PAGE_W}px;height:{PAGE_H}px;background:{CANVAS_BG};overflow:hidden;position:relative}}
.hdr{{position:absolute;left:{MARGIN_X}px;top:{HDR_Y}px;width:{CONTENT_W}px;height:{HDR_H}px;border-radius:8px;
 background:#FFFFFF;border:1px solid {BORDER};box-shadow:0 1px 2px rgba(15,23,42,.03)}}
.hdr-accent{{position:absolute;left:0;top:10px;bottom:10px;width:4px;border-radius:0 3px 3px 0;background:{NAVY_BLUE}}}
.pmeta{{position:absolute;left:18px;top:8px;font-size:10px;font-weight:700;letter-spacing:.8px;color:{COBALT};text-transform:uppercase}}
.ptitle{{position:absolute;left:18px;top:22px;font-size:18px;font-weight:700;color:{INK_900};letter-spacing:-.2px;white-space:nowrap}}
.psub{{position:absolute;left:295px;top:8px;font-size:11px;font-weight:400;color:{INK_500};white-space:nowrap;display:none}}
.slot{{position:absolute;top:7px;height:42px;border-radius:6px;background:{SURFACE_ALT};border:1px solid #CBD5E1}}
.slot i{{position:absolute;left:9px;top:3px;font-style:normal;font-size:9.5px;font-weight:600;color:{INK_700}}}
.kpi{{position:absolute;border-radius:8px;background:#FFFFFF;border:1px solid {BORDER};
 box-shadow:0 1px 2px rgba(15,23,42,.03)}}
.kpi-bar{{position:absolute;left:0;top:14px;bottom:14px;width:3px;border-radius:0 2px 2px 0;background:{NAVY_BLUE}}}
.kpi-lb{{position:absolute;left:14px;right:10px;top:10px;text-align:center;font-size:12px;font-weight:600;color:{INK_700};white-space:nowrap}}
.pn{{position:absolute;border-radius:8px;background:#FFFFFF;border:1px solid {BORDER};
 box-shadow:0 1px 2px rgba(15,23,42,.03)}}
.pn .t{{position:absolute;left:16px;top:11px;font-size:14.5px;font-weight:700;color:{INK_900};letter-spacing:-.1px;white-space:nowrap}}
.pn .s{{position:absolute;left:16px;top:31px;font-size:11.5px;font-weight:400;color:{INK_500};white-space:nowrap}}
.pn .ln{{position:absolute;left:16px;right:16px;top:50px;height:1px;background:#EEF2F6}}
"""


def bg_html(page):
    h = [f"<!DOCTYPE html><html lang='vi'><head><meta charset='utf-8'><style>{BG_CSS}</style></head><body>"]
    h.append("<div class='hdr'><div class='hdr-accent'></div>")
    h.append(f"<div class='pmeta'>Trang {page['no']}/07 · Vietnam Tourism Lakehouse</div>")
    h.append(f"<div class='ptitle'>{page['title']}</div>")
    for slot in page.get("slots", []):
        sx, label = slot[0], slot[1]
        sw = slot[4] if len(slot) > 4 else 202
        h.append(f"<div class='slot' style='left:{sx}px;width:{sw}px'><i>{label}</i></div>")
    h.append("</div>")

    kpis = page["kpis"]
    xs, ws = kpi_geometry(len(kpis))
    for i, (label, _, _, _) in enumerate(kpis):
        accent = TEAL if i % 2 == 1 else NAVY_BLUE
        h.append(
            f"<div class='kpi' style='left:{xs[i]}px;top:{KPI_Y}px;width:{ws[i]}px;height:{KPI_H}px'>"
            f"<div class='kpi-bar' style='background:{accent}'></div>"
            f"<div class='kpi-lb'>{label}</div></div>"
        )

    for _, x, y, w, hh, title, sub in page["panels"]:
        h.append(
            f"<div class='pn' style='left:{x}px;top:{y}px;width:{w}px;height:{hh}px'>"
            f"<div class='t'>{title}</div><div class='s'>{sub}</div><div class='ln'></div></div>"
        )

    h.append("</body></html>")
    return "".join(h)


def cleanup_old_resources():
    if not os.path.exists(RES_DIR):
        return
    valid_pngs = {f"bg_page{p['no']}_light.png" for p in PAGES}
    for fname in os.listdir(RES_DIR):
        if fname.endswith("_dark.png") or fname == "VietnamTourismDark.json":
            os.remove(os.path.join(RES_DIR, fname))
        elif fname.startswith("bg_page") and fname not in valid_pngs:
            os.remove(os.path.join(RES_DIR, fname))


def render_backgrounds():
    os.makedirs(BG_SRC, exist_ok=True)
    os.makedirs(RES_DIR, exist_ok=True)
    cleanup_old_resources()
    names = {}
    for p in PAGES:
        html_path = os.path.join(BG_SRC, f"bg_{p['no']}.html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(bg_html(p))
        png_name = f"bg_page{p['no']}_light.png"
        png_path = os.path.join(RES_DIR, png_name)
        profile = tempfile.mkdtemp(prefix="edge_bg_")
        # Render at 3x supersampled resolution on 1280x720 for ultra-crisp edges
        cmd = [
            EDGE,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            f"--user-data-dir={profile}",
            "--force-device-scale-factor=3",
            f"--window-size={PAGE_W},{PAGE_H}",
            "--default-background-color=00000000",
            f"--screenshot={png_path}",
            "file:///" + html_path.replace("\\", "/"),
        ]
        subprocess.run(cmd, check=True, timeout=120, capture_output=True)
        shutil.rmtree(profile, ignore_errors=True)
        if not os.path.exists(png_path):
            raise RuntimeError(f"Edge failed to render {png_path}")
        names[p["id"]] = png_name
        print(f"[bg] {png_name} ({os.path.getsize(png_path)//1024} KB)")
    return names


# ----------------------------------------------------------------------------
# 4. CLEAN EXECUTIVE THEME (Cohesive Navy / Cobalt / Teal / Slate Palette)
# ----------------------------------------------------------------------------
THEME_NAME = "VietnamTourismLight.json"


def solid(c):
    return {"solid": {"color": c}}


def build_theme():
    return {
        "name": "VietnamTourismLight",
        "dataColors": [
            COBALT,
            TEAL_MID,
            NAVY_BLUE,
            STEEL,
            SLATE_DATA,
            AMBER,
            "#0284C7",
            "#475569",
            CRIMSON,
            "#0F766E",
            "#6366F1",
            "#94A3B8",
        ],
        "background": CANVAS_BG,
        "foreground": INK_900,
        "tableAccent": COBALT,
        "visualStyles": {
            "*": {
                "*": {
                    "*": [
                        {"fontFamily": "Segoe UI"},
                        {"color": solid(INK_900)},
                    ],
                    "background": [{"show": False, "transparency": 100}],
                    "border": [{"show": False}],
                    "dropShadow": [{"show": False}],
                    "title": [{"show": False}],
                    "subTitle": [{"show": False}],
                    "header": [{"fontColor": solid(INK_900)}],
                    "labels": [{"color": solid(INK_900), "fontSize": 10.5}],
                    "categoryLabels": [{"color": solid(INK_700), "fontSize": 10.5}],
                }
            },
            "page": {
                "*": {
                    "background": [{"color": solid(CANVAS_BG), "transparency": 0}],
                    "outspace": [{"color": solid("#E2E8F0")}],
                }
            },
            "slicer": {
                "*": {
                    "general": [{"responsive": True}],
                    "header": [{"fontColor": solid(INK_700), "textSize": 10}],
                }
            },
            "card": {
                "*": {
                    "labels": [{"color": solid(INK_900), "fontSize": 25}],
                    "categoryLabels": [{"show": False}],
                }
            },
        },
    }


def write_theme():
    os.makedirs(RES_DIR, exist_ok=True)
    path = os.path.join(RES_DIR, THEME_NAME)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(build_theme(), f, indent=2, ensure_ascii=False)
    print(f"[theme] {THEME_NAME} written")


# ----------------------------------------------------------------------------
# 5. STANDARDIZED METRIC LAYER
# ----------------------------------------------------------------------------
MEASURES = {
    OBT: [
        ("Total Places", "COUNTROWS('gold_obt_place_360_profile')", "#,0"),
        ("Total Google Reviews", "SUM('gold_obt_place_360_profile'[latest_google_review_count])", "#,0"),
        ("Total YouTube Views", "SUM('gold_obt_place_360_profile'[total_youtube_views])", "#,0"),
        ("Total TikTok Views OBT", "SUM('gold_obt_place_360_profile'[total_tiktok_views])", "#,0"),
        ("Total TikTok Collects OBT", "SUM('gold_obt_place_360_profile'[total_tiktok_collects])", "#,0"),
        (
            "Weighted Rating",
            "DIVIDE(SUMX('gold_obt_place_360_profile', 'gold_obt_place_360_profile'[latest_google_rating] * 'gold_obt_place_360_profile'[latest_google_review_count]), "
            "SUMX(FILTER('gold_obt_place_360_profile', NOT ISBLANK('gold_obt_place_360_profile'[latest_google_rating])), 'gold_obt_place_360_profile'[latest_google_review_count]))",
            "0.00",
        ),
        ("Avg Rating", "AVERAGE('gold_obt_place_360_profile'[latest_google_rating])", "0.00"),
        ("Net Sentiment", "AVERAGE('gold_obt_place_360_profile'[net_sentiment_score])", "0.0"),
        ("Reviews 90d", "SUM('gold_obt_place_360_profile'[reviews_last_90d_count])", "#,0"),
        ("Avg Review Momentum", "AVERAGE('gold_obt_place_360_profile'[recent_review_momentum_pct])", "0.0"),
        ("Media Score", "LOG10(1 + SUM('gold_obt_place_360_profile'[total_youtube_views]))", "0.00"),
        ("Avg 5 Star %", "AVERAGE('gold_obt_place_360_profile'[rating_5_pct])", "0.0"),
        ("Avg 4 Star %", "AVERAGE('gold_obt_place_360_profile'[rating_4_pct])", "0.0"),
        ("Avg 3 Star %", "AVERAGE('gold_obt_place_360_profile'[rating_3_pct])", "0.0"),
        ("Avg 2 Star %", "AVERAGE('gold_obt_place_360_profile'[rating_2_pct])", "0.0"),
        ("Avg 1 Star %", "AVERAGE('gold_obt_place_360_profile'[rating_1_pct])", "0.0"),
        (
            "Leading Hotspots",
            "COUNTROWS(FILTER('gold_obt_place_360_profile', 'gold_obt_place_360_profile'[place_development_stage] = \"Leading Hotspot\")) + 0",
            "#,0",
        ),
        (
            "Rising StarsCount",
            "COUNTROWS(FILTER('gold_obt_place_360_profile', 'gold_obt_place_360_profile'[place_development_stage] = \"Rising Star\")) + 0",
            "#,0",
        ),
        (
            "Cooling At RiskCount",
            "COUNTROWS(FILTER('gold_obt_place_360_profile', 'gold_obt_place_360_profile'[place_development_stage] = \"Cooling / At Risk\")) + 0",
            "#,0",
        ),
        (
            "Declining Rating Places",
            "COUNTROWS(FILTER('gold_obt_place_360_profile', 'gold_obt_place_360_profile'[rating_trend_direction] = \"declining\")) + 0",
            "#,0",
        ),
        (
            "Hidden Gems",
            "COUNTROWS(FILTER('gold_obt_place_360_profile', NOT ISBLANK('gold_obt_place_360_profile'[latest_google_rating]) && 'gold_obt_place_360_profile'[latest_google_rating] >= 4.35 && 'gold_obt_place_360_profile'[total_youtube_views] < 50000)) + 0",
            "#,0",
        ),
    ],
    PROV: [
        ("Province Count", "DISTINCTCOUNT('gold_fct_province_tourism_summary'[province_id])", "#,0"),
        ("Province Places", "SUM('gold_fct_province_tourism_summary'[total_places_count])", "#,0"),
        ("Province Active Places", "SUM('gold_fct_province_tourism_summary'[active_places_count])", "#,0"),
        ("Province Weighted Rating", "AVERAGE('gold_fct_province_tourism_summary'[province_weighted_avg_rating])", "0.00"),
        ("Province Reviews", "SUM('gold_fct_province_tourism_summary'[total_google_review_count])", "#,0"),
        ("Province YouTube Views", "SUM('gold_fct_province_tourism_summary'[total_youtube_views])", "#,0"),
        ("Province Hotspots", "SUM('gold_fct_province_tourism_summary'[leading_hotspot_count])", "#,0"),
        ("Province Rising Stars", "SUM('gold_fct_province_tourism_summary'[rising_star_count])", "#,0"),
    ],
    CAT: [
        ("Category Rating", "AVERAGE('gold_fct_category_tourism_summary'[category_weighted_avg_rating])", "0.00"),
        ("Category Sentiment", "AVERAGE('gold_fct_category_tourism_summary'[category_net_sentiment_score])", "0.0"),
        ("Category Places", "SUM('gold_fct_category_tourism_summary'[total_places_count])", "#,0"),
    ],
    YT: [
        ("Video Count", "DISTINCTCOUNT('gold_fct_youtube_video_performance'[video_id])", "#,0"),
        ("Video Views", "SUM('gold_fct_youtube_video_performance'[latest_views])", "#,0"),
        ("Video Comments", "SUM('gold_fct_youtube_video_performance'[crawled_comment_count])", "#,0"),
        ("Channel Count", "DISTINCTCOUNT('gold_fct_youtube_video_performance'[channel_name])", "#,0"),
    ],
    TIKTOK: [
        ("TikTok Video Count", "DISTINCTCOUNT('gold_fct_tiktok_video_performance'[video_id])", "#,0"),
        ("TikTok Views", "SUM('gold_fct_tiktok_video_performance'[latest_views])", "#,0"),
        ("TikTok Collects", "SUM('gold_fct_tiktok_video_performance'[latest_collects])", "#,0"),
        ("TikTok Save Rate %", "DIVIDE(SUM('gold_fct_tiktok_video_performance'[latest_collects]) * 100.0, SUM('gold_fct_tiktok_video_performance'[latest_views]), 0)", "0.00"),
        ("TikTok Engagement Rate %", "DIVIDE(SUM('gold_fct_tiktok_video_performance'[total_engagements]) * 100.0, SUM('gold_fct_tiktok_video_performance'[latest_views]), 0)", "0.00"),
    ],
    SEAS: [
        ("Avg Weather Score", "AVERAGE('gold_fct_place_seasonality'[typical_weather_score])", "0.0"),
        ("Avg Temp C", "AVERAGE('gold_fct_place_seasonality'[typical_avg_temp_c])", "0.0"),
        ("Avg Precipitation mm", "AVERAGE('gold_fct_place_seasonality'[typical_precipitation_mm])", "#,0.0"),
        ("Dated Reviews In Month", "SUM('gold_fct_place_seasonality'[dated_reviews_in_month])", "#,0"),
        ("Avg Review Share %", "AVERAGE('gold_fct_place_seasonality'[review_share_of_year_pct])", "0.00"),
        ("Seasonality Slots", "COUNTROWS('gold_fct_place_seasonality')", "#,0"),
        ("Ideal Low Crowd Opportunities", "COUNTROWS(FILTER('gold_fct_place_seasonality', 'gold_fct_place_seasonality'[place_season_recommendation] = \"Ideal Weather\")) + 0", "#,0"),
    ],
    MON: [
        ("New Reviews", "SUM('gold_fct_place_monthly_growth'[new_reviews_count])", "#,0"),
        ("Avg Monthly Rating", "AVERAGE('gold_fct_place_monthly_growth'[monthly_avg_review_rating])", "0.00"),
        ("New Videos", "SUM('gold_fct_place_monthly_growth'[new_videos_published_count])", "#,0"),
        ("Active Places", "DISTINCTCOUNT('gold_fct_place_monthly_growth'[place_id])", "#,0"),
        ("Positive Reviews", "SUM('gold_fct_place_monthly_growth'[positive_reviews_count])", "#,0"),
        ("Neutral Reviews", "SUM('gold_fct_place_monthly_growth'[neutral_reviews_count])", "#,0"),
        ("Negative Reviews", "SUM('gold_fct_place_monthly_growth'[negative_reviews_count])", "#,0"),
    ],
    SNAP: [
        ("Avg Review Velocity", "AVERAGE('gold_fct_place_snapshot_trajectory'[review_daily_velocity])", "0.00"),
        ("Total Review Delta", "SUM('gold_fct_place_snapshot_trajectory'[review_count_delta])", "#,0"),
    ],
}

COLUMN_FORMATS = {
    OBT: {
        "latest_google_rating": "0.00",
        "latest_google_review_count": "#,0",
        "total_youtube_views": "#,0",
        "total_tiktok_views": "#,0",
        "total_tiktok_collects": "#,0",
        "net_sentiment_score": "0.0",
        "reviews_last_90d_count": "#,0",
        "recent_review_momentum_pct": "0.0",
        "total_rating_delta": "+0.00;-0.00;0.00",
    },
    PROV: {
        "national_tourism_rank": "#,0",
        "total_places_count": "#,0",
        "province_weighted_avg_rating": "0.00",
        "province_net_sentiment_score": "0.0",
        "leading_hotspot_count": "#,0",
        "rising_star_count": "#,0",
        "total_google_review_count": "#,0",
        "total_youtube_views": "#,0",
    },
    CAT: {
        "category_weighted_avg_rating": "0.00",
        "category_net_sentiment_score": "0.0",
        "total_places_count": "#,0",
    },
    YT: {
        "latest_views": "#,0",
        "crawled_comment_count": "#,0",
    },
    SNAP: {
        "google_rating": "0.00",
        "review_count_delta": "#,0",
        "review_daily_velocity": "0.00",
        "youtube_views_daily_growth": "#,0.0",
    },
}


def tmdl_quote(name):
    return f"'{name}'" if any(ch in name for ch in " %/-") else name


def update_model():
    for tbl in ALL_GOLD_TABLES:
        measures = MEASURES.get(tbl, [])
        path = os.path.join(MODEL, "definition", "tables", f"{tbl}.tmdl")
        if not os.path.exists(path):
            raise FileNotFoundError(f"Missing TMDL table file: {path}")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        nl = "\r\n" if "\r\n" in text else "\n"

        new_block = ""
        for name, expr, fmt in measures:
            qname = tmdl_quote(name)
            pat_m = re.compile(rf"(^\tmeasure {re.escape(qname)} = )([^\r\n]+)", re.M)
            if pat_m.search(text):
                text = pat_m.sub(lambda m_obj: m_obj.group(1) + expr, text, count=1)
            else:
                new_block += (
                    f"\tmeasure {qname} = {expr}{nl}"
                    f"\t\tformatString: {fmt}{nl}"
                    f"\t\tlineageTag: {uuid.uuid4()}{nl}{nl}"
                )
        if new_block:
            m = re.search(r"^table [^\r\n]+\r?\n\tlineageTag: [^\r\n]+\r?\n\r?\n", text, re.M)
            if m:
                text = text[: m.end()] + new_block + text[m.end() :]

        for col_name, fmt in COLUMN_FORMATS.get(tbl, {}).items():
            pat = re.compile(rf"(\tcolumn {col_name}\r?\n\t\tdataType: \w+\r?\n)((?:\t\t[^\r\n]*\r?\n)*)")
            mm = pat.search(text)
            if mm and "formatString" not in mm.group(2):
                text = text[: mm.end(1)] + f"\t\tformatString: {fmt}{nl}" + text[mm.end(1) :]

        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        print(f"[model] {tbl}: verified ({len(measures)} measures)")


# ----------------------------------------------------------------------------
# 6. VISUAL GENERATOR HELPERS (LARGE LEGIBLE FONTS ON 1280 x 720)
# ----------------------------------------------------------------------------
def gid():
    return uuid.uuid4().hex[:20]


def L(v):
    return {"expr": {"Literal": {"Value": str(v)}}}


def C(hex_code):
    return {"solid": {"color": L(f"'{hex_code}'")}}


def TRUE():
    return L("true")


def FALSE():
    return L("false")


def col(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def meas(entity, prop):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def p_col(entity, prop, display=None, active=True):
    p = {"field": col(entity, prop), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if active:
        p["active"] = True
    if display:
        p["displayName"] = display
    return p


def p_meas(entity, prop, display=None):
    p = {"field": meas(entity, prop), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def container_off():
    return {
        "background": [{"properties": {"show": FALSE()}}],
        "border": [{"properties": {"show": FALSE()}}],
        "dropShadow": [{"properties": {"show": FALSE()}}],
        "title": [{"properties": {"show": FALSE()}}],
    }


def visual(vtype, x, y, w, h, z, query_state=None, objects=None, sort=None, vc_objects=None):
    v = {"visualType": vtype}
    if query_state is not None:
        q = {"queryState": query_state}
        if sort:
            q["sortDefinition"] = {"sort": sort}
        v["query"] = q
    if objects:
        v["objects"] = objects
    v["visualContainerObjects"] = vc_objects if vc_objects is not None else container_off()
    v["drillFilterOtherVisuals"] = True
    return {
        "$schema": VC_SCHEMA,
        "name": gid(),
        "position": {
            "x": int(round(x)),
            "y": int(round(y)),
            "z": int(z),
            "height": int(round(h)),
            "width": int(round(w)),
            "tabOrder": int(z),
        },
        "visual": v,
    }


def inner(panel):
    _, x, y, w, h = panel[:5]
    return x + 10, y + 54, w - 20, h - 62


def axis_objects(cat_font="10.5D", show_value_axis=False, value_start=None, categorical=False):
    cat = {"labelColor": C(INK_700), "fontSize": L(cat_font), "showAxisTitle": FALSE()}
    if categorical:
        cat["axisType"] = L("'Categorical'")
    val = {
        "show": TRUE() if show_value_axis else FALSE(),
        "gridlineShow": TRUE() if show_value_axis else FALSE(),
        "gridlineColor": C("#E2E8F0"),
        "labelColor": C(INK_500),
        "fontSize": L("10D"),
        "showAxisTitle": FALSE(),
    }
    if value_start is not None:
        val["start"] = L(f"{value_start}D")
    return {"categoryAxis": [{"properties": cat}], "valueAxis": [{"properties": val}]}


def labels(show=True, color=INK_900, size="10.5D"):
    return [{"properties": {"show": TRUE() if show else FALSE(), "color": C(color), "fontSize": L(size)}}]


def kpi_card(x, w, font_size, entity, measure, display, display_units, z):
    lbl_props = {
        "color": C(INK_900),
        "fontSize": L(f"{font_size}D"),
        "fontFamily": L("'Segoe UI Semibold'"),
        "labelDisplayUnits": L(f"{display_units}D"),
    }
    return visual(
        "card",
        x + 12,
        KPI_Y + 26,
        w - 20,
        46,
        z,
        {"Values": {"projections": [p_meas(entity, measure, display)]}},
        {"labels": [{"properties": lbl_props}], "categoryLabels": [{"properties": {"show": FALSE()}}]},
    )


def slicer(slot_x, entity, prop, display, z, slot_w=202):
    vx = MARGIN_X + slot_x + 4
    vy = HDR_Y + 20
    vw = slot_w - 8
    return visual(
        "slicer",
        vx,
        vy,
        vw,
        28,
        z,
        {"Values": {"projections": [p_col(entity, prop, display)]}},
        {
            "data": [{"properties": {"mode": L("'Dropdown'")}}],
            "header": [{"properties": {"show": FALSE()}}],
            "items": [
                {
                    "properties": {
                        "fontColor": C(INK_900),
                        "background": C("#FFFFFF"),
                        "fontFamily": L("'Segoe UI'"),
                        "textSize": L("10.5D"),
                    }
                }
            ],
        },
    )


def bar(panel, cat_entity, cat_prop, cat_disp, m_entity, m_prop, m_disp, color, z, vtype="clusteredBarChart", value_start=None, cat_font="10.5D"):
    x, y, w, h = inner(panel)
    objs = {"dataPoint": [{"properties": {"fill": C(color)}}], "labels": labels(True, INK_900, "10D")}
    objs.update(axis_objects(cat_font=cat_font, value_start=value_start))
    return visual(
        vtype,
        x,
        y,
        w,
        h,
        z,
        {
            "Category": {"projections": [p_col(cat_entity, cat_prop, cat_disp)]},
            "Y": {"projections": [p_meas(m_entity, m_prop, m_disp)]},
        },
        objs,
        sort=[{"field": meas(m_entity, m_prop), "direction": "Descending"}],
    )


def table(panel, entity, cols, sort_col, z, sort_dir="Descending"):
    x, y, w, h = inner(panel)
    return visual(
        "tableEx",
        x,
        y,
        w,
        h,
        z,
        {"Values": {"projections": [p_col(entity, c, d, active=False) for c, d in cols]}},
        {
            "columnHeaders": [
                {
                    "properties": {
                        "fontColor": C(INK_900),
                        "backColor": C("#EEF2F6"),
                        "fontFamily": L("'Segoe UI Semibold'"),
                        "fontSize": L("10.5D"),
                    }
                }
            ],
            "values": [
                {
                    "properties": {
                        "fontColorPrimary": C(INK_900),
                        "backColorPrimary": C("#FFFFFF"),
                        "fontColorSecondary": C(INK_900),
                        "backColorSecondary": C(SURFACE_ALT),
                        "fontFamily": L("'Segoe UI'"),
                        "fontSize": L("10.5D"),
                    }
                }
            ],
            "grid": [{"properties": {"gridHorizontalColor": C("#E2E8F0"), "rowPadding": L("5D")}}],
        },
        sort=[{"field": col(entity, sort_col), "direction": sort_dir}],
    )


def donut(panel, cat_ent, cat_prop, cat_disp, m_ent, m_prop, m_disp, z):
    x, y, w, h = inner(panel)
    return visual(
        "donutChart",
        x,
        y,
        w,
        h,
        z,
        {
            "Category": {"projections": [p_col(cat_ent, cat_prop, cat_disp)]},
            "Y": {"projections": [p_meas(m_ent, m_prop, m_disp)]},
        },
        {
            "legend": [{"properties": {"show": TRUE(), "position": L("'Right'"), "labelColor": C(INK_700), "fontSize": L("10D")}}],
            "labels": [{"properties": {"show": TRUE(), "color": C(INK_900), "fontSize": L("10D"), "labelStyle": L("'Percent of total'")}}],
        },
    )


def scatter(panel, cat_ent, cat_prop, cat_disp, x_ent, x_prop, x_disp, y_ent, y_prop, y_disp, sz_ent, sz_prop, sz_disp, z, series=None, y_bounds=None):
    x, y, w, h = inner(panel)
    qs = {
        "Category": {"projections": [p_col(cat_ent, cat_prop, cat_disp)]},
        "X": {"projections": [p_meas(x_ent, x_prop, x_disp)]},
        "Y": {"projections": [p_meas(y_ent, y_prop, y_disp)]},
        "Size": {"projections": [p_meas(sz_ent, sz_prop, sz_disp)]},
    }
    if series:
        s_ent, s_prop, s_disp = series
        qs["Series"] = {"projections": [p_col(s_ent, s_prop, s_disp)]}
    val_props = {
        "labelColor": C(INK_500),
        "fontSize": L("10D"),
        "showAxisTitle": TRUE(),
        "titleColor": C(INK_700),
        "titleFontSize": L("10.5D"),
        "gridlineColor": C("#E2E8F0"),
    }
    if y_bounds:
        val_props["start"] = L(f"{y_bounds[0]}D")
        val_props["end"] = L(f"{y_bounds[1]}D")
    return visual(
        "scatterChart",
        x,
        y,
        w,
        h,
        z,
        qs,
        {
            "legend": [{"properties": {"show": TRUE() if series else FALSE(), "position": L("'Top'"), "labelColor": C(INK_700), "fontSize": L("10D")}}],
            "categoryAxis": [
                {
                    "properties": {
                        "labelColor": C(INK_500),
                        "fontSize": L("10D"),
                        "showAxisTitle": TRUE(),
                        "titleColor": C(INK_700),
                        "titleFontSize": L("10.5D"),
                        "gridlineShow": TRUE(),
                        "gridlineColor": C("#E2E8F0"),
                    }
                }
            ],
            "valueAxis": [{"properties": val_props}],
        },
    )


def combo(panel, cat_ent, cat_prop, cat_disp, y_ent, y_prop, y_disp, y2_ent, y2_prop, y2_disp, col_color, line_color, z, sort_field=None, sort_dir="Ascending"):
    x, y, w, h = inner(panel)
    q1, q2 = f"{y_ent}.{y_prop}", f"{y2_ent}.{y2_prop}"
    objs = axis_objects(show_value_axis=True, categorical=True, cat_font="10D")
    objs["valueAxis"][0]["properties"]["secShow"] = TRUE()
    objs["valueAxis"][0]["properties"]["secLabelColor"] = C(line_color)
    objs.update(
        {
            "legend": [{"properties": {"show": TRUE(), "position": L("'Top'"), "labelColor": C(INK_700), "fontSize": L("10D")}}],
            "dataPoint": series_colors([(q1, col_color), (q2, line_color)]),
            "lineStyles": [{"properties": {"strokeWidth": L("3D")}}],
        }
    )
    srt = [{"field": sort_field, "direction": sort_dir}] if sort_field else None
    return visual(
        "lineClusteredColumnComboChart",
        x,
        y,
        w,
        h,
        z,
        {
            "Category": {"projections": [p_col(cat_ent, cat_prop, cat_disp)]},
            "Y": {"projections": [p_meas(y_ent, y_prop, y_disp)]},
            "Y2": {"projections": [p_meas(y2_ent, y2_prop, y2_disp)]},
        },
        objs,
        sort=srt,
    )


def series_colors(pairs):
    return [{"properties": {"fill": C(c)}, "selector": {"metadata": qref}} for qref, c in pairs]


def common(page):
    vs = []
    kpis = page["kpis"]
    xs, ws = kpi_geometry(len(kpis))
    fsize = 22 if len(kpis) >= 5 else 25
    for i, (label, ent, m, units) in enumerate(kpis):
        vs.append(kpi_card(xs[i], ws[i], fsize, ent, m, label, units, 1000 + i * 100))
    for j, s in enumerate(page.get("slots", [])):
        sx, label, ent, prop = s[:4]
        sw = s[4] if len(s) > 4 else 202
        vs.append(slicer(sx, ent, prop, label, 9000 + j * 100, slot_w=sw))
    return vs


# ----------------------------------------------------------------------------
# 7. SEVEN CLEAN EXECUTIVE PAGE BUILDERS
# ----------------------------------------------------------------------------
def build_p01_overview(p):
    A, B, Cc, D = p["panels"]
    vs = common(p)
    vs.append(bar(A, OBT, "province_name", "Tỉnh/Thành", OBT, "Total Places", "Số điểm đến", COBALT, 2000))
    vs.append(donut(B, OBT, "place_development_stage_vi", "Phân khúc", OBT, "Total Places", "Số điểm đến", 2100))
    x, y, w, h = inner(Cc)
    vs.append(
        visual(
            "treemap",
            x,
            y,
            w,
            h,
            2200,
            {
                "Group": {"projections": [p_col(OBT, "primary_category_group_vi", "Nhóm du lịch")]},
                "Values": {"projections": [p_meas(OBT, "Total Places", "Số điểm đến")]},
            },
            {
                "legend": [{"properties": {"show": FALSE()}}],
                "labels": labels(True, "#FFFFFF", "10.5D"),
                "categoryLabels": [{"properties": {"show": TRUE(), "color": C("#FFFFFF"), "fontSize": L("11D")}}],
            },
            sort=[{"field": meas(OBT, "Total Places"), "direction": "Descending"}],
        )
    )
    vs.append(
        table(
            D,
            OBT,
            [
                ("national_popularity_rank", "Hạng"),
                ("place_name", "Điểm đến"),
                ("province_name", "Tỉnh/Thành"),
                ("primary_category_group_vi", "Nhóm loại hình"),
                ("latest_google_rating", "Rating"),
                ("latest_google_review_count", "Đánh giá Google"),
                ("total_youtube_views", "Lượt xem YouTube"),
                ("total_tiktok_views", "Lượt xem TikTok"),
                ("place_development_stage_vi", "Phân khúc"),
            ],
            "national_popularity_rank",
            2300,
            sort_dir="Ascending",
        )
    )
    return vs


def build_p02_province(p):
    A, B, Cc = p["panels"]
    vs = common(p)
    vs.append(
        scatter(
            A,
            PROV,
            "province_name",
            "Tỉnh/Thành",
            PROV,
            "Province Weighted Rating",
            "Điểm đánh giá gia quyền",
            PROV,
            "Province Reviews",
            "Tổng lượt đánh giá Google",
            PROV,
            "Province Places",
            "Số điểm đến",
            2000,
        )
    )
    vs.append(bar(B, PROV, "province_name", "Tỉnh/Thành", PROV, "Province YouTube Views", "Lượt xem YouTube", TEAL_MID, 2100))
    vs.append(
        table(
            Cc,
            PROV,
            [
                ("national_tourism_rank", "Hạng"),
                ("province_name", "Tỉnh/Thành"),
                ("total_places_count", "Điểm đến"),
                ("province_weighted_avg_rating", "Rating"),
                ("province_net_sentiment_score", "Cảm xúc"),
                ("leading_hotspot_count", "Dẫn đầu"),
                ("rising_star_count", "Đang lên"),
                ("top_place_name_by_views", "Địa danh đầu tàu"),
            ],
            "national_tourism_rank",
            2200,
            sort_dir="Ascending",
        )
    )
    return vs


def build_p03_place360(p):
    A, B, Cc = p["panels"]
    vs = common(p)
    vs.append(
        scatter(
            A,
            OBT,
            "place_name",
            "Điểm đến",
            OBT,
            "Media Score",
            "Độ phủ truyền thông log10(Lượt xem)",
            OBT,
            "Avg Rating",
            "Điểm Google Maps (1..5)",
            OBT,
            "Total Google Reviews",
            "Số lượng review",
            2000,
            series=(OBT, "place_development_stage_vi", "Phân khúc"),
            y_bounds=(1, 5),
        )
    )
    vs.append(donut(B, OBT, "cross_platform_quadrant_vi", "Vị thế truyền thông", OBT, "Total Places", "Số điểm đến", 2100))
    vs.append(
        table(
            Cc,
            OBT,
            [
                ("place_name", "Điểm đến"),
                ("province_name", "Tỉnh"),
                ("latest_google_rating", "Rating"),
                ("net_sentiment_score", "Cảm xúc"),
                ("total_youtube_views", "YT Views"),
                ("total_tiktok_views", "TikTok Views"),
                ("total_tiktok_collects", "Lượt lưu"),
            ],
            "latest_google_review_count",
            2200,
        )
    )
    return vs


def build_p04_reputation(p):
    A, B, Cc, D = p["panels"]
    vs = common(p)
    x, y, w, h = inner(A)
    s5, s4, s3, s2, s1 = (
        f"{OBT}.Avg 5 Star %",
        f"{OBT}.Avg 4 Star %",
        f"{OBT}.Avg 3 Star %",
        f"{OBT}.Avg 2 Star %",
        f"{OBT}.Avg 1 Star %",
    )
    objs_a = axis_objects(show_value_axis=True, cat_font="10D")
    objs_a.update(
        {
            "legend": [{"properties": {"show": TRUE(), "position": L("'Top'"), "labelColor": C(INK_700), "fontSize": L("10D")}}],
            "dataPoint": series_colors([(s5, COBALT), (s4, STEEL), (s3, "#94A3B8"), (s2, AMBER), (s1, CRIMSON)]),
        }
    )
    vs.append(
        visual(
            "hundredPercentStackedBarChart",
            x,
            y,
            w,
            h,
            2000,
            {
                "Category": {"projections": [p_col(OBT, "primary_category_group_vi", "Nhóm loại hình")]},
                "Y": {
                    "projections": [
                        p_meas(OBT, "Avg 5 Star %", "5★"),
                        p_meas(OBT, "Avg 4 Star %", "4★"),
                        p_meas(OBT, "Avg 3 Star %", "3★"),
                        p_meas(OBT, "Avg 2 Star %", "2★"),
                        p_meas(OBT, "Avg 1 Star %", "1★"),
                    ]
                },
            },
            objs_a,
        )
    )
    vs.append(bar(B, CAT, "name_vi", "Danh mục", CAT, "Category Rating", "Rating gia quyền", NAVY_BLUE, 2100, value_start=3))
    x, y, w, h = inner(Cc)
    qp, qn, qg = f"{MON}.Positive Reviews", f"{MON}.Neutral Reviews", f"{MON}.Negative Reviews"
    objs_c = axis_objects(show_value_axis=True, categorical=True, cat_font="10D")
    objs_c.update(
        {
            "legend": [{"properties": {"show": TRUE(), "position": L("'Top'"), "labelColor": C(INK_700), "fontSize": L("10D")}}],
            "dataPoint": series_colors([(qp, TEAL_MID), (qn, "#94A3B8"), (qg, CRIMSON)]),
        }
    )
    vs.append(
        visual(
            "columnChart",
            x,
            y,
            w,
            h,
            2200,
            {
                "Category": {"projections": [p_col(MON, "activity_year", "Năm")]},
                "Y": {
                    "projections": [
                        p_meas(MON, "Positive Reviews", "Tích cực (4-5★)"),
                        p_meas(MON, "Neutral Reviews", "Trung lập (3★)"),
                        p_meas(MON, "Negative Reviews", "Tiêu cực (1-2★)"),
                    ]
                },
            },
            objs_c,
            sort=[{"field": col(MON, "activity_year"), "direction": "Ascending"}],
        )
    )
    vs.append(
        table(
            D,
            OBT,
            [
                ("place_name", "Điểm đến"),
                ("province_name", "Tỉnh"),
                ("latest_google_rating", "Rating"),
                ("net_sentiment_score", "Cảm xúc"),
                ("reviews_last_90d_count", "Review 90d"),
                ("total_rating_delta", "Chênh lệch"),
                ("rating_trend_vi", "Xu hướng"),
            ],
            "reviews_last_90d_count",
            2300,
        )
    )
    return vs


def build_p05_social(p):
    A, B, Cc, D, E = p["panels"]
    vs = common(p)
    vs.append(bar(A, TIKTOK, "viral_tier_vi", "Tầng lan tỏa", TIKTOK, "TikTok Views", "Lượt xem TikTok", COBALT, 2000))
    vs.append(bar(B, TIKTOK, "place_name", "Điểm đến", TIKTOK, "TikTok Collects", "Lượt lưu (Saves)", TEAL_MID, 2100))
    vs.append(bar(Cc, YT, "channel_name", "Kênh YouTube", YT, "Video Views", "Lượt xem YouTube", NAVY_BLUE, 2200))
    vs.append(
        table(
            D,
            TIKTOK,
            [
                ("place_name", "Điểm đến"),
                ("author_nickname", "Nhà sáng tạo"),
                ("latest_views", "Lượt xem"),
                ("latest_collects", "Lượt lưu"),
                ("save_rate_pct", "Tỷ lệ lưu %"),
                ("viral_tier_vi", "Phân tầng"),
            ],
            "latest_collects",
            2300,
        )
    )
    vs.append(
        table(
            E,
            YT,
            [
                ("video_title", "Tiêu đề Vlog YouTube"),
                ("channel_name", "Kênh"),
                ("place_name", "Điểm đến"),
                ("latest_views", "Lượt xem"),
                ("crawled_comment_count", "Bình luận"),
            ],
            "latest_views",
            2400,
        )
    )
    return vs


def build_p06_weather(p):
    A, B, Cc, D = p["panels"]
    vs = common(p)
    vs.append(
        combo(
            A,
            SEAS,
            "month_label_vi",
            "Tháng",
            SEAS,
            "Dated Reviews In Month",
            "Lượng đánh giá theo tháng",
            SEAS,
            "Avg Weather Score",
            "Điểm thời tiết (0..100)",
            COBALT,
            TEAL_MID,
            2000,
            sort_field=col(SEAS, "month_label_vi"),
            sort_dir="Ascending",
        )
    )
    vs.append(donut(B, SEAS, "season_rec_vi", "Khuyến nghị", SEAS, "Seasonality Slots", "Số tổ hợp điểm-tháng", 2100))
    vs.append(
        scatter(
            Cc,
            SEAS,
            "province_name",
            "Tỉnh/Thành",
            SEAS,
            "Avg Weather Score",
            "Điểm thuận lợi thời tiết (0..100)",
            SEAS,
            "Avg Review Share %",
            "Tỷ trọng khách trung bình (%)",
            SEAS,
            "Dated Reviews In Month",
            "Số lượng review",
            2200,
        )
    )
    vs.append(
        table(
            D,
            SEAS,
            [
                ("place_name", "Điểm đến"),
                ("province_name", "Tỉnh"),
                ("month_label_vi", "Tháng"),
                ("typical_avg_temp_c", "Nhiệt độ °C"),
                ("typical_precipitation_mm", "Mưa mm"),
                ("typical_weather_score", "Điểm TT"),
                ("season_rec_vi", "Khuyến nghị"),
            ],
            "typical_weather_score",
            2300,
        )
    )
    return vs


def build_p07_growth(p):
    A, B, Cc, D = p["panels"]
    vs = common(p)
    vs.append(
        combo(
            A,
            MON,
            "activity_year",
            "Năm",
            MON,
            "New Reviews",
            "Đánh giá phát sinh",
            MON,
            "Avg Monthly Rating",
            "Rating trung bình",
            COBALT,
            TEAL_MID,
            2000,
            sort_field=col(MON, "activity_year"),
            sort_dir="Ascending",
        )
    )
    vs.append(
        scatter(
            B,
            OBT,
            "place_name",
            "Điểm đến",
            OBT,
            "Media Score",
            "Độ phủ log10(Lượt xem)",
            OBT,
            "Avg Review Momentum",
            "Tăng trưởng 90 ngày (%)",
            OBT,
            "Reviews 90d",
            "Review 90 ngày",
            2100,
            series=(OBT, "place_development_stage_vi", "Phân khúc"),
        )
    )
    vs.append(
        table(
            Cc,
            SNAP,
            [
                ("place_name", "Điểm đến"),
                ("province_name", "Tỉnh"),
                ("snapshot_date", "Ngày chụp"),
                ("google_rating", "Rating"),
                ("review_count_delta", "Tăng thêm"),
                ("review_daily_velocity", "Review/ngày"),
            ],
            "review_daily_velocity",
            2200,
        )
    )
    vs.append(
        table(
            D,
            OBT,
            [
                ("place_name", "Điểm đến"),
                ("province_name", "Tỉnh"),
                ("place_development_stage_vi", "Phân khúc"),
                ("reviews_last_90d_count", "Review 90d"),
                ("recent_review_momentum_pct", "Đà tăng %"),
                ("latest_google_rating", "Rating"),
                ("total_tiktok_collects", "Lượt lưu"),
            ],
            "recent_review_momentum_pct",
            2300,
        )
    )
    return vs


# ----------------------------------------------------------------------------
# 8. WRITE PBIR REPORT ARTIFACTS (1280 x 720)
# ----------------------------------------------------------------------------
def write_page(page, bg_name, visuals):
    pdir = os.path.join(PAGES_DIR, page["id"])
    vdir = os.path.join(pdir, "visuals")
    if os.path.exists(vdir):
        shutil.rmtree(vdir)
    os.makedirs(vdir, exist_ok=True)
    page_def = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json",
        "name": page["id"],
        "displayName": page["name"],
        "displayOption": "FitToPage",
        "height": PAGE_H,
        "width": PAGE_W,
        "objects": {
            "background": [
                {
                    "properties": {
                        "image": {
                            "image": {
                                "name": L(f"'{bg_name}'"),
                                "url": {
                                    "expr": {
                                        "ResourcePackageItem": {
                                            "PackageName": "RegisteredResources",
                                            "PackageType": 1,
                                            "ItemName": bg_name,
                                        }
                                    }
                                },
                                "scaling": L("'Fit'"),
                            }
                        },
                        "transparency": L("0D"),
                    }
                }
            ],
            "outspace": [{"properties": {"color": C(CANVAS_BG)}}],
        },
    }
    with open(os.path.join(pdir, "page.json"), "w", encoding="utf-8") as f:
        json.dump(page_def, f, indent=2, ensure_ascii=False)
    for v in visuals:
        d = os.path.join(vdir, v["name"])
        os.makedirs(d)
        with open(os.path.join(d, "visual.json"), "w", encoding="utf-8") as f:
            json.dump(v, f, indent=2, ensure_ascii=False)
    print(f"[page] {page['name']}: {len(visuals)} visuals")


def write_report_json(bg_names):
    path = os.path.join(REPORT, "definition", "report.json")
    with open(path, encoding="utf-8") as f:
        rep = json.load(f)
    base = rep["themeCollection"]["baseTheme"]
    rep["themeCollection"]["customTheme"] = {
        "name": THEME_NAME,
        "reportVersionAtImport": base.get("reportVersionAtImport"),
        "type": "RegisteredResources",
    }
    items = [{"name": THEME_NAME, "path": THEME_NAME, "type": "CustomTheme"}]
    items += [{"name": n, "path": n, "type": "Image"} for n in bg_names.values()]
    pkgs = [p for p in rep.get("resourcePackages", []) if p.get("name") != "RegisteredResources"]
    pkgs.append({"name": "RegisteredResources", "type": "RegisteredResources", "items": items})
    rep["resourcePackages"] = pkgs
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False)

    with open(os.path.join(PAGES_DIR, "pages.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
                "pageOrder": [p["id"] for p in PAGES],
                "activePageName": PAGES[0]["id"],
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    valid_ids = {p["id"] for p in PAGES}
    for d in os.listdir(PAGES_DIR):
        full = os.path.join(PAGES_DIR, d)
        if os.path.isdir(full) and d not in valid_ids:
            shutil.rmtree(full)
    print("[report] report.json + pages.json updated (7 pages, 1280x720)")


def main():
    bg = render_backgrounds()
    write_theme()
    update_model()
    builders = [
        build_p01_overview,
        build_p02_province,
        build_p03_place360,
        build_p04_reputation,
        build_p05_social,
        build_p06_weather,
        build_p07_growth,
    ]
    for page, build in zip(PAGES, builders):
        write_page(page, bg[page["id"]], build(page))
    write_report_json(bg)
    print("CLEAN EXECUTIVE 7-PAGE DASHBOARD BUILT SUCCESSFULLY")


if __name__ == "__main__":
    main()
