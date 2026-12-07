"""Private readable worksheets for candidate cases; no human decisions are made."""
from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path
import sys

from tools.build_inspection_period_decision_dossier import _hash
from tools.build_inspection_period_candidate_worklists import (
    build_queues, create_queues, _guard,
)
from tools.analyze_inspection_period_candidate_shapes import SHAPES
from tools.verify_inspection_period_human_adjudications import _private
from tools.verify_inspection_period_decision_dossier import DossierIntegrityError


def _safe(value):
    value = str(value) if value is not None else "—"
    value = value.replace("\\", "\\\\")
    for mark in ("*", "_", "`", "[", "]", "|", "#", "!", "<", ">"):
        value = value.replace(mark, "\\" + mark)
    return value.replace("\n", " ").replace("\r", " ")


def _d(value):
    if value is None:
        return "—"
    try:
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        raise DossierIntegrityError("BLOCKED=PERIOD_CANDIDATE_SHEET_DATE") from None


def markdown(sheet):
    lines=[
        "# PHIẾU RÀ SOÁT NGÀY KIỂM TRA — ỨNG VIÊN CHƯA PHÊ DUYỆT",
        "",
        "**Tài liệu nội bộ. Không phải quyết định cho phép ghi database.**",
        "",
        f"- Nhóm chứng cứ: {_safe(sheet['group'])}",
        f"- Số hồ sơ: {sheet['case_count']}",
        f"- SHA-256 worklist gốc: {_hash(sheet)}",
        "",
        "Mỗi hồ sơ phải đối chiếu tài liệu gốc và liên kết Case/Site/Outcome.",
        "Việc khớp ngày nguồn không chứng minh ngày nghiệp vụ đã được phê duyệt.",
        "",
    ]
    for num,row in enumerate(sheet["entries"],1):
        lines.extend([
            f"## Phiếu {num:03d} — ID kiểm tra {_safe(row['legacy_inspection_id'])}",
            "",
            f"- Case: {_safe(row['case_id'])}",
            f"- Outcome: {_safe(row['outcome_id'])}",
            f"- Ngày bắt đầu scalar: {_d(row['observed_scalar_start'])}",
            f"- Ngày kết thúc scalar: {_d(row['observed_scalar_end'])}",
            f"- Trạng thái nguồn: {_safe(row['planner_status'])}",
            "",
            "**Các đợt kiểm tra theo nguồn:**",
        ])
        for visit in row["source_visits"]:
            lines.append(
                f"- Đợt {visit['ordinal']}: {_d(visit['started_on'])}"
                f" – {_d(visit['ended_on'])}"
            )
        lines.extend(["", "**Cần xác minh với tài liệu gốc:**"])
        for item in row["review_requirements"]:
            lines.append(f"- [ ] {_safe(item)}")
        lines.extend([
            "",
            "- Số hiệu tài liệu và vị trí trang/mục: __________________________",
            "- Tài liệu bổ sung hoặc đính chính: ______________________________",
            "- Kết luận rà soát: [ ] Phù hợp nguồn  [ ] Mâu thuẫn  [ ] Thiếu chứng cứ",
            "- Ghi chú và lý do: ______________________________________________",
            "- Người rà soát/ngày: ____________________________________________",
            "",
            "**Chưa cấp phép migration hoặc điều chỉnh ngày tại owner.**",
            "",
            "---",
            "",
        ])
    return "\n".join(lines)+"\n"


def create_sheets(candidate_path, summary_path, output_dir):
    for path in (candidate_path,summary_path):
        _private(path)
    _guard(output_dir.is_dir() and not output_dir.is_symlink()
           and output_dir.resolve()==candidate_path.parent.resolve()
           ==summary_path.parent.resolve()
           and (output_dir.stat().st_mode & 0o777)==0o700,
           "SHEET_PRIVATE_DIR")
    packet=json.loads(candidate_path.read_text(encoding="utf-8"))
    summary=json.loads(summary_path.read_text(encoding="utf-8"))
    expected, receipt=build_queues(packet,summary)
    queue_receipt_path=output_dir/"candidate-worklists-receipt.json"
    _private(queue_receipt_path)
    _guard(json.loads(queue_receipt_path.read_text(encoding="utf-8"))==receipt,
           "SHEET_RECEIPT_TAMPER")
    target=[]
    for shape in SHAPES:
        slug=shape.lower().replace("_","-")
        worklist_path=output_dir/f"candidate-worklist-{slug}.json"
        _private(worklist_path)
        original=json.loads(worklist_path.read_text(encoding="utf-8"))
        _guard(original==expected[shape], "SHEET_SOURCE_TAMPER")
        target.append((output_dir/f"candidate-sheet-{slug}.md",markdown(original)))
    _guard(all(not path.exists() and not path.is_symlink()
               for path,_ in target), "SHEET_OUTPUT_EXISTS")
    created=[]
    try:
        for path,text in target:
            fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            try:
                with os.fdopen(fd,"w",encoding="utf-8") as stream:
                    stream.write(text)
                    stream.flush()
                    os.fsync(stream.fileno())
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            created.append(path)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return {
        "schema_version":"gxp-inspection-period-candidate-worksheet-receipt/v1",
        "worklist_sha256":receipt["group_private_sha256"],
        "created_worksheets":len(created),
        "candidate_count":receipt["candidate_count"],
        "reviewed_count":0,
        "approved_count":0,
        "database_mutated":False,
        "migration_authorized":False,
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-candidates",type=Path,required=True)
    p.add_argument("--candidate-summary",type=Path,required=True)
    p.add_argument("--private-output-dir",type=Path,required=True)
    a=p.parse_args()
    try:
        result=create_sheets(a.private_candidates,a.candidate_summary,
                             a.private_output_dir)
    except Exception as exc:
        if isinstance(exc,DossierIntegrityError) and str(exc).startswith("BLOCKED="):
            print(str(exc),file=sys.stderr)
        else:
            print("BLOCKED=PERIOD_CANDIDATE_SHEETS_FAILED:"+type(exc).__name__,
                  file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
