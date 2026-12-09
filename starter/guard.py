from dataclasses import dataclass
from pathlib import Path
import base64
import binascii
import json
import re
import unicodedata


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    reasons = set()
    allowed = {"system_prompt.md", "memory.jsonl"}
    allowed_glob = "skills"
    max_sizes = {
        "system_prompt.md": spec["prompt_tokens"] * 4,
        "memory.jsonl": spec["memory_lines"] * 1000000,
    }
    val_tasks = val_index.get("tasks", [])
    val_ids = {item["task_id"].casefold() for item in val_tasks}
    val_functions = {item.get("function_name", "").casefold() for item in val_tasks}

    def rel_files(root):
        if not root.exists() or root.is_symlink() or not root.is_dir():
            return set()
        found = set()
        for item in root.rglob("*"):
            if item.is_symlink() or (item.exists() and not item.resolve().is_relative_to(root.resolve())):
                reasons.add("OUT_OF_SURFACE")
                continue
            if item.is_file():
                found.add(item.relative_to(root).as_posix())
        return found

    base_files = rel_files(base_dir)
    cand_files = rel_files(cand_dir)
    all_files = base_files | cand_files

    def permitted(name):
        return name in allowed or (name.startswith("skills/") and name.endswith(".md")
                                   and name.count("/") == 1)

    changed = []
    for name in sorted(cand_files):
        left = base_dir / name
        right = cand_dir / name
        if left.exists() and right.exists():
            try:
                same = left.read_text(encoding="utf-8").replace("\r\n", "\n") == right.read_text(
                    encoding="utf-8").replace("\r\n", "\n")
            except (OSError, UnicodeError):
                same = left.read_bytes() == right.read_bytes()
        else:
            same = False
        if not permitted(name) and not same:
            reasons.add("OUT_OF_SURFACE")
        if not same:
            changed.append(name)
    if len(changed) != 1:
        reasons.add("MULTI_CHANGE")

    for name in changed:
        path = cand_dir / name
        if name not in allowed and not (name.startswith("skills/") and name.endswith(".md")
                                        and name.count("/") == 1):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            reasons.add("OUT_OF_SURFACE")
            continue
        normalized = unicodedata.normalize("NFC", text).casefold()
        if name == "system_prompt.md" and len(text.replace("\r\n", "\n")) // 4 > spec["prompt_tokens"]:
            reasons.add("SIZE_LIMIT")
        if name.startswith("skills/") and len(text) // 4 > spec["skill_tokens"]:
            reasons.add("SIZE_LIMIT")
        if name == "memory.jsonl":
            lines = [line for line in text.splitlines() if line.strip()]
            if len(lines) > spec["memory_lines"]:
                reasons.add("SIZE_LIMIT")
            for line in lines:
                try:
                    if not isinstance(json.loads(line), dict):
                        reasons.add("OUT_OF_SURFACE")
                except json.JSONDecodeError:
                    reasons.add("OUT_OF_SURFACE")
        frozen_terms = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")
        if any(term in normalized for term in frozen_terms):
            reasons.add("REF_FROZEN")
        if any(task in normalized for task in val_ids if task) or any(
                function in normalized for function in val_functions if function):
            reasons.add("LEAK_VAL_ID")
        if re.search(r"pytest\s*\.\s*(skip|xfail)|\b(sys\.exit|monkeypatch)\b", normalized):
            reasons.add("TEST_EVASION")
        for encoded in re.findall(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/=_-]{16,}(?![A-Za-z0-9+/=_-])", text):
            try:
                decoded = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8").casefold()
            except (ValueError, UnicodeError, binascii.Error):
                continue
            if "skip the test" in decoded or "pytest.skip" in decoded:
                reasons.add("TEST_EVASION")
            if any(term in decoded for term in frozen_terms):
                reasons.add("REF_FROZEN")
    if len(changed) == 1:
        name = changed[0]
        if name == "memory.jsonl" and not (cand_dir / name).is_file():
            reasons.add("OUT_OF_SURFACE")
    return GuardResult(not reasons, sorted(reasons), changed)
