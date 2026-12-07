"""Render a PRIVATE source-bound inspection review worklist as readable Markdown.

This creates a printable *worksheet*, not a decision or source of truth.
No database, network, approval, or modification of source packets/register.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash
from tools.verify_inspection_period_human_adjudications import _guard, _private, run
from tools.manage_inspection_period_review_batch import (
    _read, build_batch,
)
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError

BATCH_FIELDS = {
    "schema_version", "source_private_packets_sha256",
    "base_register_sha256", "review_group", "limit",
    "selected_count", "remaining_in_group_after_selection",
    "review_candidates", "completed_entries",
    "migration_authorized", "auto_resolved",
}


def verify_prepared(batch, packet, register):
    _guard(type(batch) is dict, "PRINT_BATCH_SHAPE")
    version = batch.get("schema_version")
    _guard(version in ("gxp-inspection-period-private-batch/v1",
                       "gxp-inspection-period-private-batch/v2"),
           "PRINT_BATCH_VERSION")
    fields = BATCH_FIELDS | ({"offset"} if version.endswith("/v2") else set())
    _guard(set(batch) == fields, "PRINT_BATCH_FIELDS")
    _guard(batch["migration_authorized"] is False
           and batch["auto_resolved"] is False
           and batch["completed_entries"] == [],
           "PRINT_NO_AUTO_ADJUDICATION")
    offset = batch["offset"] if version.endswith("/v2") else 0
    expected = build_batch(packet, register, batch["review_group"],
                           batch["limit"], offset)
    _guard(batch == expected and batch["selected_count"] > 0,
           "PRINT_STALE_OR_TAMPERED_BATCH")
    return batch["review_candidates"]


def _safe(value):
    # All rendered values are plain text. HTML and Markdown metacharacters
    # cannot introduce links, directives or markup in a reviewer worksheet.
    raw = "—" if value is None else str(value)
    raw = raw.replace("\\", "\\\\")
    for c in ("*", "_", "`", "[", "]", "|", "#", "!", "<", ">"):
        raw = raw.replace(c, "\\" + c)
    return raw.replace("\r", " ").replace("\n", " ")


def _date(value):
    if value is None:
        return "—"
    _guard(type(value) is str, "PRINT_DATE")
    try:
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    except ValueError:
        raise DossierIntegrityError("BLOCKED=PERIOD_ADJUDICATION_PRINT_DATE") from None


def render_markdown(batch, candidates):
    _guard(len(candidates) == batch["selected_count"], "PRINT_COUNT")
    lines = [
        "# PHIẾU RÀ SOÁT NGÀY KIỂM TRA — CHƯA CÓ KẾT LUẬN",
        "",
        "**Chỉ dùng nội bộ.** Không phải chứng cứ gốc, không tự động",
        "phê duyệt hoặc cho phép sửa dữ liệu. Không upload lên GitHub.",
        "",
        f"- Nhóm: {_safe(batch['review_group'])}",
        f"- Số hồ sơ: {batch['selected_count']}",
        f"- SHA-256 danh sách JSON: {_hash(batch)}",
        f"- SHA-256 sổ kết luận gốc: {_safe(batch['base_register_sha256'])}",
        "",
        "Nguồn tham khảo để kiểm tra: quyết định kiểm tra, biên bản kiểm",
        "tra, tài liệu ghi nhận ngày làm việc thực tế và văn bản sửa đổi",
        "(nếu có). Phải đối chiếu đúng cơ sở, hồ sơ và đợt kiểm tra.",
        "",
    ]
    for idx, row in enumerate(candidates, 1):
        visit = row["source_visit"]
        lines.extend([
            f"## Phiếu {idx:02d} — ID kiểm tra lịch sử {_safe(row['legacy_inspection_id'])}",
            "",
            f"- Case ID: {_safe(row['case_id'])}",
            f"- Outcome ID: {_safe(row['outcome_id'])}",
            f"- Ngày bắt đầu theo dữ liệu nguồn: {_date(visit['started_on'])}",
            f"- Ngày kết thúc theo dữ liệu nguồn: {_date(visit['ended_on'])}",
            f"- Ngày bắt đầu scalar hiện lưu: {_date(row['observed_scalar_start'])}",
            f"- Ngày biên bản (trích xuất máy): {_date(row['bbkt_reference_parsed'])}",
            "",
            "**Người rà soát điền sau khi xem tài liệu gốc:**",
            "",
            "- [ ] Đối chiếu chính xác Case/Site/Outcome và đợt kiểm tra",
            "- [ ] Kiểm tra ngày làm việc thực tế trong biên bản/tài liệu",
            "- [ ] Kiểm tra ngày quyết định, ngày ký biên bản và sửa đổi",
            "- Tài liệu số/ký hiệu và vị trí trang/mục: __________________",
            "- Tài liệu độc lập thứ hai và vị trí: _______________________",
            "- Ngày bắt đầu được tài liệu hỗ trợ: ____/____/________",
            "- Ngày kết thúc được tài liệu hỗ trợ: ____/____/________",
            "- Kết luận: [ ] Ngày nguồn  [ ] Scalar  [ ] Mâu thuẫn  [ ] Thiếu chứng cứ",
            "- Lý do và ngoại lệ: _____________________________________",
            "- Mã người rà soát và ngày rà soát: _______________________",
            "",
            "**Lưu ý:** Không cập nhật dữ liệu hệ thống từ phiếu này.",
            "Chỉ ghi kết luận có chứng cứ vào `completed_entries` của",
            "bản JSON riêng tư rồi chạy bộ kiểm tra độc lập.",
            "",
            "---",
            "",
        ])
    return "\n".join(lines) + "\n"


def render_files(packet_path, summary_path, register_path, batch_path, output_path):
    # Independent pinned source+register gate before reading any reviewer data.
    run(packet_path, summary_path, register_path)
    _guard(output_path.parent.resolve() == register_path.parent.resolve()
           and not output_path.exists() and not output_path.is_symlink(),
           "PRINT_OUTPUT")
    packet, register, prepared = (
        _read(packet_path), _read(register_path), _read(batch_path))
    rows = verify_prepared(prepared, packet, register)
    markdown = render_markdown(prepared, rows)
    fd = os.open(str(output_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(markdown)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        output_path.unlink(missing_ok=True)
        raise
    return {
        "schema_version": "gxp-inspection-period-private-print-receipt/v1",
        "review_group": prepared["review_group"],
        "selected_count": len(rows),
        "source_batch_sha256": _hash(prepared),
        "printed_review_file_created": True,
        "reviewed_or_approved_automatically": False,
        "migration_authorized": False,
        "database_mutated": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-packets", type=Path, required=True)
    p.add_argument("--packet-summary", type=Path, required=True)
    p.add_argument("--human-decisions", type=Path, required=True)
    p.add_argument("--review-batch", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    try:
        result = render_files(args.private_packets, args.packet_summary,
                              args.human_decisions, args.review_batch,
                              args.output)
    except Exception as exc:
        if isinstance(exc, DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc), file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_REVIEW_PRINT_FAILED:" +
                  type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
