# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci
from math import comb


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        expected = set(lock["tasks"])
        if len(base) != len(expected) or len(cand) != len(expected):
            raise EvidenceError("So luong task khong khop lock")
        base_rows = [TraceRow.from_dict(row) for row in base]
        cand_rows = [TraceRow.from_dict(row) for row in cand]
        if {row.task_id for row in base_rows} != expected or {row.task_id for row in cand_rows} != expected:
            raise EvidenceError("Tap task khong khop lock")
        if len({row.task_id for row in base_rows}) != len(base_rows) or len({row.task_id for row in cand_rows}) != len(cand_rows):
            raise EvidenceError("Task bi trung")
        common = None
        for rows, version, config_hash in ((base_rows, "v0", lock["base_hash"]),
                                           (cand_rows, "v1", lock["cand_hash"])):
            for row in rows:
                item = lock["tasks"][row.task_id]
                if (row.split != "val" or row.version != version or row.config_hash != config_hash
                        or row.task_hash != item["sha256"] or row.family != item["family"]
                        or row.protected != item["protected"] or row.evaluator_hash != lock["evaluator_hash"]
                        or row.budget_hash != lock["budget_hash"] or row.lock_hash != lock["lock_hash"]):
                    raise EvidenceError("Metadata trace khong khop lock")
                calls = row.usage.get("call_ids")
                if not isinstance(calls, list) or not 1 <= len(calls) <= 3 or len(set(calls)) != len(calls):
                    raise EvidenceError("Usage call_ids khong hop le")
                settings = (row.mode, row.model, row.seed, row.run_id)
                common = settings if common is None else common
                if settings != common:
                    raise EvidenceError("Hai nhanh khac dieu kien do")
        base_by_id = {row.task_id: row for row in base_rows}
        cand_by_id = {row.task_id: row for row in cand_rows}
        for index, task_id in enumerate(sorted(expected)):
            expected_base, expected_cand = ((2 * index, 2 * index + 1)
                                           if index % 2 == 0 else (2 * index + 1, 2 * index))
            if (base_by_id[task_id].pair_order, cand_by_id[task_id].pair_order) != (expected_base, expected_cand):
                raise EvidenceError("pair_order khong hop le")
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, EvidenceError):
            raise
        raise EvidenceError("Bang chung khong hop le") from exc


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    left = {row["task_id"]: row for row in base}
    right = {row["task_id"]: row for row in cand}
    if set(left) != set(right):
        raise EvidenceError("Khac tap task")
    n11 = n00 = b = c = c_protected = 0
    flips = []
    for task_id in sorted(left):
        before, after = bool(left[task_id]["passed"]), bool(right[task_id]["passed"])
        if before and after:
            n11 += 1
        elif not before and not after:
            n00 += 1
        else:
            direction = "b" if not before and after else "c"
            if direction == "b":
                b += 1
            else:
                c += 1
                if task_id in protected:
                    c_protected += 1
            flips.append({"task_id": task_id, "family": left[task_id]["family"],
                          "direction": direction, "protected": task_id in protected})
    return {"n11": n11, "b": b, "c": c, "n00": n00,
            "c_protected": c_protected, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b va c phai la so nguyen khong am")
    total = b + c
    if total == 0:
        return 1.0
    tail = sum(comb(total, i) for i in range(min(b, c) + 1)) / (2 ** total)
    return min(1.0, 2 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    failures = []
    table = stats.get("table", stats)
    gain = table["b"] - table["c"]
    if gain < prereg["min_net_gain"]:
        failures.append(f"Net gain {gain} nho hon nguong {prereg['min_net_gain']}")
    if table["c"] > prereg["max_broken"]:
        failures.append(f"So bai bi lam hong {table['c']} vuot nguong {prereg['max_broken']}")
    if table["c_protected"] > prereg["max_protected_broken"]:
        failures.append("Lam hong bai protected")
    if stats["critical"] > prereg["max_critical"]:
        failures.append(f"So loi critical {stats['critical']} vuot nguong")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        failures.append(f"Token tang {stats['token_increase_pct']} vuot nguong")
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"]:
        failures.append(f"p-value {stats['p_value']} vuot alpha {prereg['alpha']}")
    return ("REJECT", failures) if failures else ("ACCEPT", [])
