import { formatCompactDate, formatStatusLabel } from "../../lib/presentation";
import type { CaseWorkspace, LifecycleActionReadiness } from "../../types";
import { caseReadinessReason } from "./caseReadinessReason";

export type CaseGuidanceTarget = "application" | "assessment" | "inspection" | "plan" | "team" | "period" | "outcome" | "capa" | "final" | "approval" | "certificate" | "certificate_edit" | "certificate_promote" | "lifecycle";

type Guidance = { key: string; label: string; available: boolean; reason: string | null; target: CaseGuidanceTarget; relatedId?: string };

const guidanceGroups: { label: string; targets: readonly CaseGuidanceTarget[] }[] = [
  { label: "Hồ sơ đăng ký", targets: ["application", "assessment"] },
  { label: "Kiểm tra thực tế", targets: ["inspection", "plan", "team", "period", "outcome", "final"] },
  { label: "Báo cáo khắc phục", targets: ["capa"] },
  { label: "Trình và chứng nhận", targets: ["approval", "certificate", "certificate_edit", "certificate_promote"] },
  { label: "Trạng thái hồ sơ", targets: ["lifecycle"] },
];

function certificateLabel(certificate: CaseWorkspace["linked_gxp_certificates"][number]) {
  const number = certificate.certificate_number?.trim();
  return [
    number && !/^\?+$/.test(number) ? number : "chưa có số GCN",
    certificate.certificate_type,
    certificate.issue_date ? `cấp ${formatCompactDate(certificate.issue_date)}` : null,
  ].filter(Boolean).join(" · ");
}

/** Lists only backend-provided readiness. Navigation never performs a write. */
export function CaseNextActions({ workspace, onNavigate }: {
  workspace: CaseWorkspace;
  onNavigate: (target: CaseGuidanceTarget, relatedId?: string) => void;
}) {
  const actions: Guidance[] = [];
  const add = (action: LifecycleActionReadiness | null | undefined, target: CaseGuidanceTarget, label?: string, relatedId?: string) => {
    if (action) actions.push({ key: `${target}:${relatedId ?? ""}:${action.action_key}`, label: label ?? action.label, available: action.available === true, reason: action.reason_code, target, relatedId });
  };
  for (const action of workspace.stage_edit_actions ?? []) {
    if (action.action_key === "edit_case_application") add(action, "application");
    else if (action.action_key === "edit_case_assessment") add(action, "assessment");
    else if (action.action_key === "edit_inspection_plan") add(action, "plan");
  }
  const team = workspace.inspection?.team_edit_readiness;
  if (team) actions.push({ key: "team", label: team.label, available: team.available === true, reason: team.reason_code, target: "team" });
  const periods = workspace.inspection?.inspection_period_edit_readiness;
  if (periods) actions.push({ key: "periods", label: periods.label, available: periods.available === true, reason: periods.reason_code, target: "period" });
  add(workspace.inspection?.outcome_edit_readiness, "outcome");
  for (const action of workspace.remediation?.actions ?? []) {
    const [kind, cycleId] = action.action_key.split(":");
    const labels: Record<string, string> = { create_capa_cycle: "Thêm vòng khắc phục", update_capa_cycle: "Cập nhật vòng khắc phục", submit_capa_cycle: "Ghi nhận tiếp nhận khắc phục", assess_capa_cycle: "Đánh giá khắc phục" };
    if (!labels[kind]) continue;
    const cycle = cycleId ? workspace.remediation?.cycles?.find(item => item.capa_cycle_id === cycleId) : undefined;
    if (cycleId && !cycle) continue;
    add(action, "capa", `${labels[kind]}${cycle ? ` — lần ${cycle.round_no}` : ""}`, cycleId);
  }
  add(workspace.inspection?.final_evaluation_readiness, "final");
  for (const action of workspace.inspection?.approval_actions ?? []) add(action, "approval");
  const issue = workspace.certificate_issue_readiness;
  if (issue?.action_key === "issue_certificate" && issue.certificate_type === workspace.case_summary.gxp_type) actions.push({ key: "certificate", label: issue.label, available: issue.available === true, reason: issue.reason_code, target: "certificate" });
  const certificates = workspace.linked_gxp_certificates ?? [];
  const labels = certificates.map(certificateLabel);
  for (const [index, certificate] of certificates.entries()) {
    const label = labels[index];
    const occurrences = labels.filter(value => value === label).length;
    const identity = occurrences > 1 ? `${label} (bản ghi ${labels.slice(0, index + 1).filter(value => value === label).length})` : label;
    for (const action of certificate.action_readiness ?? []) {
      if (action.action_key === "edit_latest_version") {
        actions.push({ key: `certificate-edit:${certificate.certificate_id}`, label: `Hoàn thiện chứng nhận ${identity}`, available: action.available === true, reason: action.reason_code, target: "certificate_edit", relatedId: certificate.certificate_id });
      } else if (action.action_key === "promote_current") {
        actions.push({ key: `certificate-promote:${certificate.certificate_id}`, label: `Xử lý hiện hành chứng nhận ${identity}`, available: action.available === true, reason: action.reason_code, target: "certificate_promote", relatedId: certificate.certificate_id });
      }
    }
  }
  for (const action of workspace.transition_actions ?? []) {
    add(action, "lifecycle", action.target_state && action.label === action.target_state ? `Chuyển: ${formatStatusLabel(action.target_state)}` : action.label);
  }
  const available = actions.filter(item => item.available);
  const blocked = actions.filter(item => !item.available);
  const missingStages = ([["edit_case_application", "hồ sơ đăng ký"], ["edit_case_assessment", "thẩm định"], ["edit_inspection_plan", "kế hoạch kiểm tra"]] as const)
    .filter(([key]) => !(workspace.stage_edit_actions ?? []).some(action => action.action_key === key))
    .map(([, label]) => label);
  const evidence = workspace.business_evidence;
  const certificateRecordLabels = { none: "chưa có bản ghi chứng nhận liên kết", incomplete: "có bản ghi chứng nhận chưa đủ thông tin", recorded_not_current: "có bản ghi chứng nhận đầy đủ chưa hiện hành", current: "có bản ghi chứng nhận hiện hành" } as const;
  return <section aria-label="Bước xử lý tiếp theo" className="case-next-actions">
    <div className="case-next-actions-heading"><strong>Bước xử lý tiếp theo</strong><span>Trạng thái hồ sơ: {formatStatusLabel(workspace.case_summary.state)}</span></div>
    {evidence?.certified_case_without_complete_certificate_record
      ? <p className="case-next-actions-warning">Cần đối chiếu: hồ sơ đã chuyển trạng thái nhưng chưa có bản ghi chứng nhận đầy đủ.</p> : null}
    <details>
      <summary>Thao tác hồ sơ · {available.length} sẵn sàng{blocked.length ? `, ${blocked.length} chưa đủ điều kiện` : ""}</summary>
      {available.length ? <div className="case-next-actions-groups">{guidanceGroups.map(group => {
        const items = available.filter(item => group.targets.includes(item.target));
        return items.length > 0 ? <div key={group.label}>
          <h4>{group.label}</h4>
          <div className="case-next-actions-list">{items.map(item =>
            <button className="secondary" key={item.key} onClick={() => onNavigate(item.target, item.relatedId)} type="button">Đến: {item.label}</button>)}</div>
        </div> : null;
      })}</div> : <p className="workspace-note">Chưa có thao tác sẵn sàng trong hồ sơ này.</p>}
      {blocked.length ? <details><summary>Chưa đủ điều kiện ({blocked.length})</summary><ul>
        {blocked.map(item => <li key={item.key}><strong>{item.label}:</strong> {item.reason ? caseReadinessReason(item.reason) : "Chưa có lý do."}</li>)}
      </ul></details> : null}
      {evidence ? <p className="workspace-note">Dữ kiện hồ sơ: {evidence.final_evaluation_recorded ? "đã ghi nhận đánh giá cuối" : "chưa ghi nhận đánh giá cuối"}; {evidence.latest_capa_status ? `khắc phục gần nhất: ${formatStatusLabel(evidence.latest_capa_status)}; ` : ""}PCT hoàn tất: {evidence.completed_pct_count}; CT hoàn tất: {evidence.completed_ct_count}; {certificateRecordLabels[evidence.certificate_record_state] ?? "chưa xác định tình trạng bản ghi chứng nhận"}.</p> : null}
      {missingStages.length ? <p className="workspace-note">Chưa có thông tin điều kiện thao tác cho {missingStages.join(", ")}.</p> : null}
    </details>
  </section>;
}
