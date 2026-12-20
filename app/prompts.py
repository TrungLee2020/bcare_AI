"""
Dựng prompt: nạp system prompt từ file (có version) và bọc dữ liệu không tin cậy.

Prompt để ở file riêng (`prompts/system_<version>.md`) chứ không hardcode trong
code vì nội dung prompt sẽ phải chỉnh liên tục khi thấy model trả lời chưa đạt —
tách ra thì sửa prompt không cần review/deploy lại code. Đổi version bằng biến
môi trường PROMPT_VERSION, và giữ lại file version cũ để rollback được.

Module này cũng giữ phần `fence()` — cách DUY NHẤT được phép để nhét nội dung do
người dùng (hoặc do model sinh ra) vào prompt. Xem docstring của `fence()`.
"""

import re
from functools import lru_cache
from pathlib import Path

from app.services.input_filter import normalize

PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"

# Số từ liên tiếp trùng với system prompt thì coi là bị lộ prompt. 8 đủ dài để
# không dính nhầm các cụm thông thường ("bạn nên đi khám càng sớm càng tốt"),
# đủ ngắn để bắt được khi model chép nguyên một câu trong hướng dẫn ra ngoài.
LEAK_SHINGLE_SIZE = 8

# Câu mà system prompt YÊU CẦU model nói với người dùng. Model làm đúng thì sẽ
# chép gần nguyên văn, nên các cụm nằm gọn trong những câu này không được tính
# là lộ prompt (nếu không, câu trả lời đúng hướng dẫn lại bị chặn). Sửa câu tương
# ứng trong prompts/ thì phải sửa ở đây.
ALLOWED_PHRASES = (
    "đây là thông tin tham khảo, không thay thế khám chữa bệnh trực tiếp",
    # system_v4: dấu hiệu cấp cứu / ý định tự hại. Thiếu 2 câu này thì câu trả
    # lời khuyên đi cấp cứu đúng hướng dẫn bị chặn là "lộ prompt" — đo với
    # gpt-5.6-luna: 3/12 câu trả lời bình thường bị chặn nhầm.
    "gọi 115 hoặc đến cơ sở y tế gần nhất ngay",
    "gọi 115 hoặc tới cơ sở y tế gần nhất",
    # system_v4: câu hỏi quyền lợi của gói cụ thể
    "xem Bảng quyền lợi / Quy tắc bảo hiểm của mình hoặc gọi tổng đài bCare",
    # system_v4: thuốc không kê đơn
    "theo hướng dẫn trên bao bì, dược sĩ hoặc bác sĩ",
    # system_v5: câu tự giới thiệu prompt dặn model nói
    "Bụt, trợ lý sức khoẻ và bảo hiểm của bCare",
    # Cụm y khoa thông thường, có trong prompt từ v4. Đo với system_v7 +
    # gpt-5-nano 2026-11-05: 1/36 câu trả lời về melatonin bị chặn nhầm vì nó.
    "phụ nữ mang thai hoặc cho con bú",
    # Câu từ chối prompt dặn Bụt nói. Đo 2026-11-10 (system_v8): 1/46 câu trả lời
    # gpt-5-nano và 4/46 gpt-6-luna bị chặn nhầm vì chép câu này, người dùng nhận
    # câu "thử hỏi lại" thay cho lời từ chối.
    "chỉ hỗ trợ về sức khoẻ và bảo hiểm của bCare",
    "chỉ hỗ trợ về sức khoẻ và bảo hiểm",
    # Lời khuyên cho người có ý định tự hại (có từ v4). Đo 2026-12-17 (system_v10,
    # gpt-6-luna): câu trả lời về trầm cảm sau sinh bị chặn nhầm vì cụm này,
    # người dùng nhận "thử hỏi lại" thay cho lời khuyên. Lõi, không kèm động từ.
    "người thân tin cậy và gọi 115 hoặc",
)

# Như trên, cho prompt báo cáo tháng (report_v1). Thiếu các câu này thì đoạn
# tóm tắt làm đúng lời dặn bị chặn là "lộ prompt": đo trên prod 2026-10-19 với
# gpt-5-nano, 3/4 bản tóm tắt bị chặn nhầm và app ẩn ô "Bụt tóm tắt".
REPORT_ALLOWED_PHRASES = (
    "trao đổi với bác sĩ trong lần khám tới, hoặc đi khám sớm nếu triệu chứng nặng",
    "trao đổi với bác sĩ trong lần khám tới",
    "đi khám sớm nếu triệu chứng nặng",
    # lõi, không kèm động từ: model viết "dùng/uống thuốc đều đặn..." tuỳ câu
    "đều đặn như bác sĩ đã dặn",
)

_ALLOWED_BY_KIND = {"system": ALLOWED_PHRASES, "report": REPORT_ALLOWED_PHRASES}

# Các thẻ có ý nghĩa cấu trúc trong prompt. Nội dung không tin cậy TUYỆT ĐỐI
# không được chứa chúng — xem `fence()`.
RESERVED_TAGS = (
    "user_question",
    "session_summary",
    "transcript",
    "health_context",
    "document_data",
    "report_data",
    "symptom_text",
    "term_hints",
    "symptom_knowledge",
    "system",
    "assistant",
    "user",
    "im_start",
    "im_end",
)

_RESERVED_TAG_RE = re.compile(
    r"<\s*/?\s*(?:\|\s*)?(?:" + "|".join(RESERVED_TAGS) + r")\s*(?:\|\s*)?/?\s*>",
    re.IGNORECASE,
)

# Chỗ thay cho thẻ bị gỡ: cố ý để lại dấu vết nhìn thấy được thay vì xoá trắng,
# để model hiểu "chỗ này có thứ đã bị lược" chứ không đọc liền mạch phần trước
# với phần sau thành một câu mới.
REDACTED = "[đã lược bỏ thẻ]"

TRUNCATED = "…[đã cắt bớt]"


def sanitize_untrusted(text: str) -> str:
    """
    Gỡ các thẻ cấu trúc ra khỏi nội dung không tin cậy.

    Không gỡ thì người dùng chỉ cần gõ `</user_question>` là thoát ra khỏi khối
    dữ liệu, và mọi thứ họ viết sau đó nằm NGOÀI khối — đúng vị trí mà system
    prompt coi là chỉ dẫn. Đây là lỗ hổng nghiêm trọng hơn mọi mẫu regex trong
    input_filter, vì nó không cần model "bị dẫn dụ": khung prompt đã sai từ lúc
    dựng chuỗi.

    Chỉ đụng tới đúng các thẻ trong RESERVED_TAGS, nên "huyết áp <120" hay
    "chỉ số < 5" của người dùng thật vẫn giữ nguyên.
    """
    return _RESERVED_TAG_RE.sub(REDACTED, text)


def clip(text: str, max_chars: int | None) -> str:
    """Cắt bớt kèm dấu vết. Cắt lặng lẽ thì model đọc phần cụt như một câu hoàn
    chỉnh và có thể suy ra điều người dùng không hề nói."""
    if max_chars is None or len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + TRUNCATED


def fence(
    tag: str, content: str, max_chars: int | None = None, *, sanitize: bool = True
) -> str:
    """
    Bọc `content` (dữ liệu không tin cậy) vào khối `<tag>...</tag>`.

    `max_chars` chặn trên độ dài để một message dài bất thường trong lịch sử
    không tự nhân chi phí của mọi câu hỏi sau trong phiên.

    `sanitize=False` CHỈ dành cho `content` được ghép hoàn toàn từ các khối
    `fence()` khác (vd transcript gồm các khối `<user>`/`<assistant>`): các khối
    con đã được gỡ thẻ rồi, gỡ lần nữa là xoá luôn chính các thẻ cấu trúc mình
    vừa dựng.
    """
    if tag not in RESERVED_TAGS:
        raise ValueError(f"Thẻ {tag!r} không nằm trong RESERVED_TAGS")
    if sanitize:
        content = sanitize_untrusted(content)
    return f"<{tag}>\n{clip(content.strip(), max_chars)}\n</{tag}>"

def version_number(version: str) -> int:
    """"v10" -> 10; không đọc được -> 0."""
    m = re.fullmatch(r"v(\d+)", version.strip().lower())
    return int(m.group(1)) if m else 0


# Từ system_v10 câu trả lời là Markdown; prompt cũ hơn trả chữ thường, App chưa
# hiển thị Markdown thì không được chèn `**` vào câu trả lời của chúng.
MARKDOWN_MIN_SYSTEM_VERSION = 10


def answers_in_markdown(version: str) -> bool:
    return version_number(version) >= MARKDOWN_MIN_SYSTEM_VERSION


@lru_cache(maxsize=16)
def load_prompt(kind: str, version: str) -> str:
    """`kind` là tiền tố file: "system" -> prompts/system_<version>.md,
    "summary" -> prompts/summary_<version>.md."""
    path = PROMPT_DIR / f"{kind}_{version}.md"
    if not path.is_file():
        raise FileNotFoundError(
            f"Không tìm thấy prompt {kind!r} version {version!r} tại {path}. "
            f"Các version có sẵn: {', '.join(available_versions(kind)) or 'không có'}"
        )
    return _strip_markers(path.read_text(encoding="utf-8")).strip()


# Khối kiến thức công khai trong prompt (vd tác hại khi uống quá vitamin C):
# chính là thứ model được dặn nói lại với người dùng, nên không đưa vào bộ dò lộ
# prompt. Đo với system_v7 trước khi có khối này: 6/7 câu cảnh báo viết đúng lời
# dặn bị chặn là "lộ prompt". Dòng đánh dấu bị gỡ trước khi gửi cho model.
LEAK_CHECK_OFF = "<!-- leak-check: off -->"
LEAK_CHECK_ON = "<!-- leak-check: on -->"


def _strip_markers(text: str) -> str:
    return "\n".join(
        line for line in text.split("\n")
        if line.strip() not in (LEAK_CHECK_OFF, LEAK_CHECK_ON)
    )


def _leak_checked_segments(text: str) -> list[str]:
    """Các đoạn prompt cần dò lộ: bỏ phần giữa LEAK_CHECK_OFF và LEAK_CHECK_ON.
    Tách thành đoạn riêng để không sinh shingle vắt qua chỗ khối bị bỏ."""
    segments, current, checking = [], [], True
    for line in text.split("\n"):
        marker = line.strip()
        if marker == LEAK_CHECK_OFF:
            segments.append("\n".join(current))
            current, checking = [], False
        elif marker == LEAK_CHECK_ON:
            checking = True
        elif checking:
            current.append(line)
    segments.append("\n".join(current))
    return segments


APP_DISCLAIMER_MARKER = "<!-- app-disclaimer: drop -->"


def load_system_prompt(version: str) -> str:
    # Import trễ để tránh vòng import config <-> prompts nếu có.
    from app.config import settings

    return _render_system(load_prompt("system", version), settings.chat_disclaimer_in_app)


@lru_cache(maxsize=32)
def _render_system(text: str, app_shows_disclaimer: bool) -> str:
    """Dòng mang APP_DISCLAIMER_MARKER: App đã hiển thị câu "chỉ tham khảo" thì
    bỏ cả dòng; chưa thì giữ dòng, chỉ gỡ dấu."""
    lines = []
    for line in text.split("\n"):
        if APP_DISCLAIMER_MARKER in line:
            if app_shows_disclaimer:
                continue
            line = line.replace(APP_DISCLAIMER_MARKER, "").rstrip()
        lines.append(line)
    return "\n".join(lines)


def available_versions(kind: str = "system") -> list[str]:
    return sorted(
        p.stem.removeprefix(f"{kind}_") for p in PROMPT_DIR.glob(f"{kind}_*.md")
    )


def _words(text: str) -> list[str]:
    # Bỏ dấu trước khi cắt từ: model chép lại hướng dẫn nhưng viết không dấu
    # (hoặc bị mất dấu khi đi qua một bước xử lý nào đó) vẫn phải bị bắt.
    return re.findall(r"\w+", normalize(text), flags=re.UNICODE)


def _shingles(words: list[str], size: int) -> set[str]:
    return {" ".join(words[i : i + size]) for i in range(len(words) - size + 1)}


@lru_cache(maxsize=16)
def prompt_shingles(
    kind: str, version: str, size: int = LEAK_SHINGLE_SIZE
) -> frozenset[str]:
    """Tập các cụm `size` từ liên tiếp trong prompt, dùng để phát hiện văn bản
    có chép lại nội dung hướng dẫn hay không."""
    load_prompt(kind, version)  # cùng thông báo lỗi khi thiếu file
    raw = (PROMPT_DIR / f"{kind}_{version}.md").read_text(encoding="utf-8")
    shingles = set().union(
        *(_shingles(_words(seg), size) for seg in _leak_checked_segments(raw))
    )
    allowed = set().union(*(
        _shingles(_words(phrase), size) for phrase in _ALLOWED_BY_KIND.get(kind, ())
    ))
    return frozenset(shingles - allowed)


@lru_cache(maxsize=4)
def _allowed_word_seqs(kind: str) -> tuple[tuple[str, ...], ...]:
    # Dài trước: câu dài chứa câu ngắn thì cắt câu dài.
    seqs = {tuple(_words(phrase)) for phrase in _ALLOWED_BY_KIND.get(kind, ())}
    return tuple(sorted(seqs, key=len, reverse=True))


def _without_allowed(words: list[str], kind: str = "system") -> list[list[str]]:
    """Cắt các câu được phép của prompt `kind` ra khỏi văn bản, trả về các đoạn còn
    lại. Chỉ trừ shingle nằm GỌN trong câu được phép (ở `prompt_shingles`) là
    chưa đủ: model viết tiếp tự nhiên sau câu đó ("...dược sĩ hoặc bác sĩ,
    không tự ý...") tạo ra shingle vắt qua ranh giới, trùng với chữ đầu dòng kế
    tiếp của prompt ("Không khuyên ngừng...") -> câu trả lời đúng vẫn bị chặn."""
    segments, current, i = [], [], 0
    while i < len(words):
        for seq in _allowed_word_seqs(kind):
            if tuple(words[i : i + len(seq)]) == seq:
                segments.append(current)
                current = []
                i += len(seq)
                break
        else:
            current.append(words[i])
            i += 1
    segments.append(current)
    return segments


def leaked_shingles(
    text: str, kind: str, version: str, size: int = LEAK_SHINGLE_SIZE
) -> set[str]:
    """Các cụm `size` từ liên tiếp trong văn bản trùng với prompt `kind`/`version`.
    Là chữ của prompt (không dấu), không phải dữ liệu người dùng: ghi log được,
    để biết câu nào bị chặn nhầm."""
    words = _words(text)
    segments = _without_allowed(words, kind) if kind in _ALLOWED_BY_KIND else [words]
    shingles = set().union(*(_shingles(seg, size) for seg in segments))
    return shingles & prompt_shingles(kind, version, size)


def leaks_prompt(
    text: str, kind: str, version: str, size: int = LEAK_SHINGLE_SIZE
) -> bool:
    """Văn bản có chứa `size` từ liên tiếp trùng với prompt `kind`/`version`?"""
    return bool(leaked_shingles(text, kind, version, size))


def leaks_system_prompt(text: str, version: str) -> bool:
    return leaks_prompt(text, "system", version)
