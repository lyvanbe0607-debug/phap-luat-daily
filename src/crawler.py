
import re
import requests
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from urllib.parse import urljoin
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo


# =====================================================
# CẤU HÌNH NGUỒN DỮ LIỆU
# =====================================================

RSS_URLS = [
    "https://congbao.chinhphu.vn/cac_van_ban_moi_ban_hanh.rss",
    "http://congbao.chinhphu.vn/cac_van_ban_moi_ban_hanh.rss",
]

HTML_URL = (
    "https://vanban.chinhphu.vn/"
    "he-thong-van-ban?classid=1"
)

BASE_URL = "https://vanban.chinhphu.vn"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "application/rss+xml, application/xml, "
        "text/xml, text/html, */*"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}


def vietnam_today():
    """Lấy ngày hiện tại theo múi giờ Việt Nam."""
    return datetime.now(
        ZoneInfo("Asia/Ho_Chi_Minh")
    ).date()


def parse_date(value):
    """Chuyển các định dạng ngày thường gặp thành date."""
    if not value:
        return None

    value = str(value).strip()

    formats = [
        "%d/%m/%Y",
        "%Y-%m-%d",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(
                value[:19],
                fmt
            ).date()
        except ValueError:
            continue

    try:
        return parsedate_to_datetime(value).date()
    except (TypeError, ValueError, OverflowError):
        return None


def extract_document_number(text):
    """Tìm số hiệu văn bản trong tiêu đề hoặc nội dung."""
    if not text:
        return ""

    patterns = [
        r"\b\d+/\d{4}/VBHN-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/NĐ-CP\b",
        r"\b\d+/\d{4}/NQ-CP\b",
        r"\b\d+/\d{4}/QĐ-TTg\b",
        r"\b\d+/\d{4}/TT-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/QH\d+\b",
        r"\b\d+/\d{4}/CT-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/CĐ-[A-ZĐ-]+\b",
        r"\b\d+/\d{4}/[A-ZĐ-]+\b",
    ]

    for pattern in patterns:
        match = re.search(
            pattern,
            text,
            flags=re.IGNORECASE
        )

        if match:
            return match.group(0).strip()

    return ""


def detect_document_type(so_hieu):
    """Phân loại văn bản theo số hiệu."""
    value = (so_hieu or "").upper()

    types = {
        "/NĐ-CP": "Nghị định",
        "/NQ-CP": "Nghị quyết",
        "/QĐ-TTG": "Quyết định",
        "/TT-": "Thông tư",
        "/QH": "Luật/Nghị quyết Quốc hội",
        "VBHN": "Văn bản hợp nhất",
        "/CT-": "Chỉ thị",
        "/CĐ-": "Công điện",
    }

    for marker, name in types.items():
        if marker in value:
            return name

    return "Văn bản pháp luật"


def local_name(tag):
    """Lấy tên thẻ XML, bỏ phần namespace."""
    return tag.rsplit("}", 1)[-1].lower()


def get_xml_value(element, names):
    """Tìm nội dung một trường trong RSS hoặc Atom."""
    for child in element.iter():
        if local_name(child.tag) in names:
            value = child.text or ""

            if value.strip():
                return value.strip()

            href = child.attrib.get("href")
            if href:
                return href.strip()

    return ""


def fetch_rss(days=3, max_items=30):
    """Đọc văn bản mới từ RSS Công báo Chính phủ."""
    errors = []

    today = vietnam_today()
    from_date = today - timedelta(days=days)

    for feed_url in RSS_URLS:
        try:
            print(f"Đang truy cập RSS: {feed_url}")

            response = requests.get(
                feed_url,
                headers=HEADERS,
                timeout=30
            )

            print(f"HTTP RSS: {response.status_code}")
            response.raise_for_status()

            root = ET.fromstring(response.content)

            items = [
                element
                for element in root.iter()
                if local_name(element.tag) in ("item", "entry")
            ]

            if not items:
                raise ValueError(
                    "RSS không có mục item hoặc entry."
                )

            documents = []
            seen = set()

            for item in items:
                title = get_xml_value(
                    item,
                    {"title"}
                )

                link = get_xml_value(
                    item,
                    {"link"}
                )

                description = get_xml_value(
                    item,
                    {"description", "summary", "content"}
                )

                pub_date = get_xml_value(
                    item,
                    {"pubdate", "published", "updated", "date"}
                )

                if not link:
                    continue

                url = urljoin(feed_url, link)

                if url in seen:
                    continue

                seen.add(url)

                combined_text = (
                    title + " " + description
                )

                so_hieu = extract_document_number(
                    combined_text
                )

                # Ngày trong tiêu đề/nội dung được ưu tiên.
                date_match = re.search(
                    r"\b\d{2}/\d{2}/\d{4}\b",
                    combined_text
                )

                issue_date = (
                    date_match.group(0)
                    if date_match
                    else ""
                )

                feed_date = parse_date(pub_date)

                # Dùng ngày RSS để lọc thời gian,
                # không tự coi ngày đăng RSS là ngày ban hành.
                filter_date = (
                    parse_date(issue_date)
                    or feed_date
                )

                if filter_date and filter_date < from_date:
                    continue

                documents.append({
                    "title": title or so_hieu or "Văn bản mới",
                    "url": url,
                    "so_hieu": so_hieu,
                    "loai": detect_document_type(so_hieu),
                    "ngay_ban_hanh": issue_date,
                    "ngay_hieu_luc": "",
                    "co_quan": "",
                })

                if len(documents) >= max_items:
                    break

            if documents:
                print(
                    f"RSS tìm thấy {len(documents)} văn bản."
                )
                return documents

            raise ValueError(
                "RSS đọc được nhưng không có văn bản "
                "phù hợp trong khoảng thời gian yêu cầu."
            )

        except Exception as exc:
            message = (
                f"{feed_url}: "
                f"{type(exc).__name__}: {exc}"
            )

            print(message)
            errors.append(message)

    raise RuntimeError(
        "Không thể đọc nguồn RSS. "
        + " | ".join(errors)
    )


def fetch_html(days=3, max_items=30):
    """Nguồn dự phòng: trang hệ thống văn bản Chính phủ."""
    print(f"Đang truy cập HTML: {HTML_URL}")

    response = requests.get(
        HTML_URL,
        headers=HEADERS,
        timeout=30
    )

    print(f"HTTP HTML: {response.status_code}")
    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    today = vietnam_today()
    from_date = today - timedelta(days=days)

    documents = []
    seen = set()

    for link in soup.find_all("a", href=True):
        text = link.get_text(" ", strip=True)

        match = re.search(
            r"(.+?)\s+(\d{2}/\d{2}/\d{4})$",
            text
        )

        if not match:
            continue

        so_hieu = match.group(1).strip()
        ngay_ban_hanh = match.group(2)

        if "/" not in so_hieu:
            continue

        document_date = parse_date(ngay_ban_hanh)

        if not document_date:
            continue

        if document_date < from_date:
            continue

        url = urljoin(BASE_URL, link.get("href"))

        if url in seen:
            continue

        seen.add(url)

        container = link.parent
        title = ""

        if container:
            container_text = container.get_text(
                " ",
                strip=True
            )

            title = container_text.replace(
                text,
                "",
                1
            ).strip()

        if not title and container and container.parent:
            parent_text = container.parent.get_text(
                " ",
                strip=True
            )

            title = parent_text.replace(
                text,
                "",
                1
            ).strip()

        title = re.sub(
            r"^\d{2}/\d{2}/\d{4}\s*",
            "",
            title
        )

        title = re.sub(
            r"\s*Tài liệu đính kèm.*$",
            "",
            title
        ).strip()

        documents.append({
            "title": title or so_hieu,
            "url": url,
            "so_hieu": so_hieu,
            "loai": detect_document_type(so_hieu),
            "ngay_ban_hanh": ngay_ban_hanh,
            "ngay_hieu_luc": "",
            "co_quan": "",
        })

        if len(documents) >= max_items:
            break

    if not documents:
        raise RuntimeError(
            "Trang HTML truy cập được nhưng "
            "không tìm thấy văn bản phù hợp."
        )

    print(
        f"HTML tìm thấy {len(documents)} văn bản."
    )

    return documents


def get_new_documents(days=3, max_items=30):
    """
    Ưu tiên RSS.
    Nếu RSS lỗi, thử trang HTML dự phòng.
    Chỉ báo lỗi khi cả hai nguồn đều thất bại.
    """

    try:
        return fetch_rss(
            days=days,
            max_items=max_items
        )

    except Exception as rss_error:
        print(
            "RSS không hoạt động: "
            f"{type(rss_error).__name__}: {rss_error}"
        )

    try:
        return fetch_html(
            days=days,
            max_items=max_items
        )

    except Exception as html_error:
        raise RuntimeError(
            "CẢ HAI NGUỒN DỮ LIỆU ĐỀU KHÔNG TRUY CẬP ĐƯỢC.\n"
            f"RSS: {rss_error}\n"
            f"HTML: {type(html_error).__name__}: {html_error}"
        ) from html_error


if __name__ == "__main__":
    documents = get_new_documents(
        days=3,
        max_items=30
    )

    for index, document in enumerate(documents, 1):
        print("=" * 70)
        print(f"{index}. {document['so_hieu']}")
        print(document["title"])
        print(document["ngay_ban_hanh"])
        print(document["url"])
