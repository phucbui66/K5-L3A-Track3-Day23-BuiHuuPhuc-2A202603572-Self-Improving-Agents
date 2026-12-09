from pathlib import Path
import json
import shutil

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards phai khong am")
    selected = clusters[:min(3, max_cards)]
    cards = []
    for cluster in clusters:
        if cluster.get("split") != "dev":
            raise ValueError("Proposer chi nhan trace dev")
    for cluster in selected:
        events = []
        for evidence in cluster.get("evidence", []):
            event = evidence.get("event", {})
            events.append({key: event[key] for key in ("suite", "passed", "attempt", "failed_tags")
                           if key in event})
        cards.append({"key": cluster["key"], "count": len(cluster.get("task_ids", [])),
                      "events": events})
    config_dir = Path(config_dir)
    config = {
        "prompt": (config_dir / "system_prompt.md").read_text(encoding="utf-8"),
        "skills": {path.relative_to(config_dir).as_posix(): path.read_text(encoding="utf-8")
                   for path in sorted((config_dir / "skills").glob("*.md"))},
        "memory": (config_dir / "memory.jsonl").read_text(encoding="utf-8"),
    }
    payload = json.dumps({"split": "dev", "cards": cards, "config": config},
                         ensure_ascii=False, sort_keys=True)
    return [
        {"role": "system", "content": "Reflect on the development failures and propose one focused improvement."},
        {"role": "user", "content": payload},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thu muc ung vien da ton tai")
    allowed = {"edit_prompt": "system_prompt.md", "add_memory": "memory.jsonl",
               "add_skill": proposal.target_file}
    if proposal.change_type not in allowed or proposal.target_file != allowed[proposal.change_type]:
        raise ValueError("Proposal khong hop le")
    target = base_dir / proposal.target_file
    if proposal.change_type == "add_skill" and target.exists():
        raise ValueError("Skill da ton tai")
    if not target.is_file() and proposal.change_type != "add_skill":
        raise OSError("Thieu tep muc tieu")
    before = target.read_text(encoding="utf-8") if target.is_file() else ""
    if proposal.change_type == "edit_prompt":
        after = proposal.content
    elif proposal.change_type == "add_skill":
        after = proposal.content
    else:
        lines = proposal.content.strip().splitlines()
        if not lines or len(lines) > 5:
            raise ValueError("Memory khong hop le")
        for line in lines:
            if not isinstance(json.loads(line), dict):
                raise ValueError("Memory phai la JSON object")
        after = before.rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir)
    target_out = out_dir / proposal.target_file
    target_out.parent.mkdir(parents=True, exist_ok=True)
    target_out.write_text(after, encoding="utf-8", newline="\n")
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
