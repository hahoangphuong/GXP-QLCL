import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CaseWorkspace } from "../../types";
import { CaseInspectionWorkspace } from "./CaseInspectionWorkspace";

const workspace = {
  case_summary: { id: "case-uuid", site_id: "site-uuid", production_line_id: "line-uuid", applicable_standard: "WHO-GMP" },
  inspection: { plan_row_version: 3, outcome_row_version: 6, plan_start_on: null, plan_end_on: null,
    plan_decision_reference: "QD-01", plan_decision_date: "2026-08-01", decision_document_hint: null,
    inspected_on: "2026-07-01", executed_on: "2026-08-06", minutes_recorded_on: "2026-08-07",
    minutes_recorded_time: null, compliance_due_on: null, outcome_result: "C", team_display_text: "Inspector A",
    outcome_edit_readiness: { action_key: "edit_inspection_outcome", label: "Sửa kết quả kiểm tra", available: true, reason_code: null, required_permissions: ["inspection.edit"], expected_version: 6 },
    team: null, inspection_period_segments: [{ id: "period-uuid", ordinal: 1, started_on: "2026-08-05", ended_on: "2026-08-06" }], final_evaluation: null },
} as unknown as CaseWorkspace;

afterEach(cleanup);
function inspection(planSave = vi.fn(), outcomeSave = vi.fn(), value = workspace) {
  return <CaseInspectionWorkspace caseWorkspace={value} onInspectionPlanSave={planSave} onInspectionOutcomeSave={outcomeSave}
    onInspectionPeriodSegmentsSave={vi.fn()} onInspectionTeamSave={vi.fn()} onLoadInspectionTeamIdentityOptions={vi.fn()}
    onCreateApprovalSubmission={vi.fn()} onCompleteApprovalSubmission={vi.fn()} onTransitionCase={vi.fn()} />;
}

describe("inspection presentation preserves canonical owners", () => {
  it("groups the decision, actual date and report date; shows team and result separately", () => {
    const { container } = render(inspection());
    expect(Array.from(container.querySelectorAll(".inspection-decision-fields .detail-label")).map(node => node.textContent))
      .toEqual(["Số/Tham chiếu QĐKT", "Ngày QĐKT"]);
    expect(container.querySelector(".inspection-team-section")).toContainElement(screen.getByText("Thanh tra viên"));
    expect(container.querySelector(".inspection-date-fields")).toContainElement(screen.getByText("Ngày kiểm tra"));
    expect(container.querySelector(".inspection-date-fields")).toHaveTextContent("05-08-2026 - 06-08-2026");
    expect(container.querySelector(".inspection-date-fields")).toContainElement(screen.getByText("Ngày viết báo cáo"));
    expect(container.querySelector(".inspection-result-fields")).toContainElement(screen.getByText("Tiêu chuẩn áp dụng"));
    expect(container.querySelector(".inspection-result-fields")).toContainElement(screen.getByText("Đánh giá kết quả"));
    expect(container.querySelector(".inspection-result-fields")).toContainElement(screen.getByRole("button", { name: "Sửa Kết quả kiểm tra" }));
    for (const label of ["QĐKT legacy (chỉ đọc)", "Biên bản legacy (chỉ đọc)", "Thời điểm thực hiện", "Gợi ý tài liệu legacy (chỉ đọc)"]) {
      expect(screen.queryByText(label)).not.toBeInTheDocument();
    }
    for (const label of ["Từ ngày", "Đến ngày", "Tên bảng kế hoạch", "Giờ biên bản"]) {
      expect(screen.getByText(label)).not.toBeVisible();
    }
    expect(screen.getByRole("button", { name: "Sửa đoàn kiểm tra" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Chốt đánh giá cuối cùng" })).toBeDisabled();
    expect(screen.queryByText("Kết quả thẩm định")).not.toBeInTheDocument();
  });

  it.each([
    ["historical single date without an authorized period", "2026-07-01", null, null, [], "Chưa có"],
    ["historical range without an authorized period", "2026-07-01", "2026-07-03", "KNOWN", [], "Chưa có"],
    ["historical visit with an authorized period", "2018-01-24", null, "KNOWN", [{ id: "imported-day", ordinal: 1, started_on: "2018-01-24", ended_on: "2018-01-24" }], "24-01-2018"],
    ["new single visit", null, null, "KNOWN", [{ id: "day", ordinal: 1, started_on: "2026-08-05", ended_on: "2026-08-05" }], "05-08-2026"],
    ["several visits", "2026-07-01", "2026-07-03", "KNOWN", [
      { id: "first", ordinal: 1, started_on: "2026-08-05", ended_on: "2026-08-05" },
      { id: "second", ordinal: 2, started_on: "2026-08-09", ended_on: "2026-08-10" },
    ], "Lần 1: 05-08-2026 Lần 2: 09-08-2026 - 10-08-2026"],
    ["missing period", null, null, "MISSING", [], "Chưa có"],
    ["unresolved source", "2026-07-01", null, "UNRESOLVED", [], "Chưa có"],
    ["end only", null, "2026-07-03", null, [], "Chưa có"],
  ] as const)("displays only the actual inspection date for %s", (_case, inspected_on, inspected_to_on, inspection_period_state, segments, expected) => {
    const { container } = render(inspection(vi.fn(), vi.fn(), { ...workspace, inspection: {
      ...workspace.inspection, inspected_on, inspected_to_on, inspection_period_state, inspection_period_segments: segments.map(segment => ({ ...segment })),
    } }));
    const dates = within(container.querySelector<HTMLElement>(".inspection-date-fields")!);
    expect(dates.getByText(expected)).toBeVisible();
    expect(dates.queryByText("06-08-2026")).not.toBeInTheDocument();
    expect(dates.getByRole("button", { name: "Sửa Ngày biên bản" })).toHaveTextContent("07-08-2026");
  });

  it("clears the inspection date on changing to a case with no actual date", () => {
    const planSave = vi.fn();
    const outcomeSave = vi.fn();
    const { container, rerender } = render(inspection(planSave, outcomeSave));
    expect(within(container.querySelector<HTMLElement>(".inspection-date-fields")!).getByText("05-08-2026 - 06-08-2026")).toBeVisible();
    rerender(inspection(planSave, outcomeSave, { ...workspace,
      case_summary: { ...workspace.case_summary, id: "another-case" },
      inspection: { ...workspace.inspection, inspected_on: null, inspected_to_on: null, inspection_period_segments: [], inspection_period_state: "MISSING" },
    }));
    const dates = within(container.querySelector<HTMLElement>(".inspection-date-fields")!);
    expect(dates.getByText("Chưa có")).toBeVisible();
    expect(dates.queryByText("05-08-2026 - 06-08-2026")).not.toBeInTheDocument();
    expect(planSave).not.toHaveBeenCalled();
    expect(outcomeSave).not.toHaveBeenCalled();
  });

  it.each([403, 409, 422])("keeps outcome draft and version after %s without retry", async status => {
    const save = vi.fn().mockRejectedValue(Object.assign(new Error("fixture rejection"), { status }));
    render(inspection(vi.fn(), save));
    fireEvent.keyDown(screen.getByRole("button", { name: "Sửa Kết quả kiểm tra" }), { key: "F2" });
    fireEvent.change(screen.getByLabelText("Kết quả kiểm tra"), { target: { value: "draft outcome" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Lưu Đánh giá kết quả" })));
    expect(save).toHaveBeenCalledExactlyOnceWith({ expected_version: 6, outcome_result: "draft outcome" });
    expect(screen.getByRole("alert")).toHaveTextContent(status === 403 ? "không có quyền" : status === 409 ? "đã bị thay đổi" : "chưa hợp lệ");
    expect(screen.getByLabelText("Kết quả kiểm tra")).toHaveValue("draft outcome");
    fireEvent.keyDown(screen.getByLabelText("Kết quả kiểm tra"), { key: "Escape" });
    expect(screen.getByRole("button", { name: "Sửa Kết quả kiểm tra" })).toHaveTextContent("C");
    expect(save).toHaveBeenCalledOnce();
  });

  it("preserves decision draft while pending and sends only the plan owner token", async () => {
    let rejectSave!: (error: Error) => void;
    const save = vi.fn(() => new Promise<void>((_resolve, reject) => { rejectSave = reject; }));
    const { rerender } = render(inspection(save));
    fireEvent.keyDown(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" }), { key: "Enter" });
    fireEvent.change(screen.getByLabelText("Số/Tham chiếu QĐKT"), { target: { value: "draft decision" } });
    fireEvent.keyDown(screen.getByLabelText("Số/Tham chiếu QĐKT"), { key: "Enter" });
    expect(screen.getByLabelText("Số/Tham chiếu QĐKT")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Hủy sửa Số/Tham chiếu QĐKT" })).toBeDisabled();
    expect(save).toHaveBeenCalledExactlyOnceWith({ expected_version: 3, decision_reference: "draft decision" });
    rerender(inspection(save, vi.fn(), { ...workspace, inspection: { ...workspace.inspection, plan_decision_reference: "remote decision" } }));
    await act(async () => rejectSave(Object.assign(new Error("stale"), { status: 409 })));
    expect(screen.getByLabelText("Số/Tham chiếu QĐKT")).toHaveValue("draft decision");
    expect(save).toHaveBeenCalledOnce();
    fireEvent.keyDown(screen.getByLabelText("Số/Tham chiếu QĐKT"), { key: "Escape" });
    expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("remote decision");
  });
});
