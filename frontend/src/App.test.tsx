import "@testing-library/jest-dom/vitest";
import { useLayoutEffect } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import { FACILITY_TAB_LABELS, type FacilityTab } from "./features/search/facilityTabs";
import { CASE_EVENT_LABELS } from "./features/search/EventWorkspace";
import { clearOidcSession } from "./lib/storage";
import type { FacilitySearchPage, FacilitySearchResult, OidcSession } from "./types";

const apiMocks = vi.hoisted(() => ({
  assessCapaCycle: vi.fn(),
  createCapaCycle: vi.fn(),
  createInspectionCase: vi.fn(),
  createChangeRequest: vi.fn(),
  createChangeRequestDetail: vi.fn(),
  issueChangeRequestBusinessEligibilitySuccessor: vi.fn(),
  issueChangeRequestCertificateSuccessor: vi.fn(),
  updateChangeRequest: vi.fn(),
  updateChangeRequestDetail: vi.fn(),
  upsertChangeApproval: vi.fn(),
  transitionChangeRequest: vi.fn(),
  getAppStatus: vi.fn(),
  getCurrentIdentity: vi.fn(),
  getAdminSystemStatus: vi.fn(),
  getDashboardSummary: vi.fn().mockResolvedValue({
    total_facilities: 18,
    total_cases: 42,
    active_cases: 12,
    waiting_inspection: 4,
    waiting_certificate_decision: 3,
    active_certificates: 9,
    expiring_certificates_90_days: 2,
    incomplete_changes: 1,
    queue: [],
  }),
  searchFacilities: vi.fn().mockResolvedValue({ items: [], total_count: 0, offset: 0, limit: 100 }),
  getFacilityWorkspace: vi.fn().mockResolvedValue(null),
  getCaseDetail: vi.fn().mockResolvedValue(null),
  getCaseWorkspace: vi.fn().mockResolvedValue(null),
  getChangeRequestWorkspace: vi.fn().mockResolvedValue(null),
  upsertCaseApplication: vi.fn(),
  upsertCaseAssessment: vi.fn(),
  upsertEvaluationScope: vi.fn(),
  upsertInspectionPlan: vi.fn(),
  upsertInspectionOutcome: vi.fn(),
  finalizeInspectionOutcome: vi.fn(),
  upsertInspectionPeriodSegments: vi.fn(),
  createInspectionApprovalSubmission: vi.fn(),
  completeInspectionApprovalSubmission: vi.fn(),
  transitionCase: vi.fn(),
  listSiteGxpCertificates: vi.fn().mockResolvedValue({ items: [] }),
  getGxpCertificateDetail: vi.fn().mockResolvedValue(null),
  promoteGxpCertificateCurrent: vi.fn(),
  upsertGxpCertificateLatestVersion: vi.fn(),
  issueGxpCertificate: vi.fn(),
  listSiteBusinessEligibilityCertificates: vi.fn().mockResolvedValue({ items: [], issue_readiness: null }),
  getBusinessEligibilityDetail: vi.fn().mockResolvedValue(null),
  getGxpCertificateVersionHistory: vi.fn(),
  getBusinessEligibilityVersionHistory: vi.fn(),
  getBusinessEligibilityGxpSourceEvidence: vi.fn(),
  getGxpCertificateDocumentMetadata: vi.fn(),
  getBusinessEligibilityDocumentMetadata: vi.fn(),
  issueBusinessEligibility: vi.fn(),
  upsertBusinessEligibilityLatestVersion: vi.fn(),
  promoteBusinessEligibilityCurrent: vi.fn(),
  getDocumentDetail: vi.fn().mockResolvedValue(null),
  openCaseDocumentCurrentContent: vi.fn().mockResolvedValue({
    blob: new Blob(["doc"]),
    contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    filename: "document.docx",
  }),
  openCapaCycleDocumentCurrentContent: vi.fn().mockResolvedValue({
    blob: new Blob(["doc"]),
    contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    filename: "document.docx",
  }),
  openApprovalSubmissionDocumentCurrentContent: vi.fn().mockResolvedValue({
    blob: new Blob(["doc"]),
    contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    filename: "document.docx",
  }),
  getGenerationRun: vi.fn().mockResolvedValue(null),
  listCases: vi.fn().mockResolvedValue([]),
  listCompanies: vi.fn().mockResolvedValue([]),
  listSites: vi.fn().mockResolvedValue([]),
  getCompany: vi.fn(),
  correctCompanyProfile: vi.fn(),
  createCompany: vi.fn(),
  getSite: vi.fn(),
  correctSiteProfile: vi.fn(),
  createSite: vi.fn(),
  prepareDocument: vi.fn(),
  getCaseInspectionPlanRuntimeReadiness: vi.fn(),
  getCaseQdKtReadiness: vi.fn(),
  getCaseQdKtCurrentTeam: vi.fn(),
  renderCaseInspectionPlan: vi.fn(),
  renderTemplateDocx: vi.fn(),
  submitCapaCycle: vi.fn(),
  updateCapaCycle: vi.fn(),
}));

const oidcMocks = vi.hoisted(() => ({
  loadGoogleIdentityScript: vi.fn().mockResolvedValue(undefined),
  decodeOidcCredential: vi.fn(),
  isOidcSessionValid: vi.fn<(session: OidcSession | null) => boolean>(() => false),
}));

// Observe the committed DOM before SearchPage's passive request effects run.
const contextCommit = vi.hoisted(() => ({ observe: vi.fn() }));
const searchResultCommit = vi.hoisted(() => ({ observe: vi.fn() }));
const certificateWorkspaceCommit = vi.hoisted(() => ({ observe: vi.fn() }));
vi.mock("./features/search/FacilityTable", async (importOriginal) => {
  const original = await importOriginal<typeof import("./features/search/FacilityTable")>();
  const { useLayoutEffect, createElement } = await import("react");
  return {
    FacilityTable: (props: Parameters<typeof original.FacilityTable>[0]) => {
      useLayoutEffect(() => {
        contextCommit.observe(props.selectedResultKey);
        searchResultCommit.observe({
          hasMore: props.hasMore,
          loading: props.loading,
          resultKeys: props.rows.map((row) => row.result_key),
          selectedResultKey: props.selectedResultKey,
        });
      });
      return createElement(original.FacilityTable, props);
    },
  };
});

vi.mock("./features/search/FacilityWorkspaceTabs", async (importOriginal) => {
  const original = await importOriginal<typeof import("./features/search/FacilityWorkspaceTabs")>();
  const { useLayoutEffect, createElement } = await import("react");
  return {
    FacilityWorkspaceTabs: (props: Parameters<typeof original.FacilityWorkspaceTabs>[0]) => {
      useLayoutEffect(() => {
        certificateWorkspaceCommit.observe({
          eligibilityDetailId: props.eligibilityCertificateDetail?.business_eligibility_certificate_id ?? null,
          eligibilityDetailFacility: props.eligibilityCertificateDetail?.facility_name ?? null,
          eligibilityIssueAvailable: props.eligibilityIssueReadiness?.available ?? null,
          eligibilityIssueLabel: props.eligibilityIssueReadiness?.label ?? null,
          selectedEligibilityId: props.selectedEligibilityCertificateId,
          gxpDetailId: props.gxpCertificateDetail?.certificate_id ?? null,
          gxpDetailFacility: props.gxpCertificateDetail?.facility_name ?? null,
          selectedGxpId: props.selectedGxpCertificateId,
        });
      });
      return createElement(original.FacilityWorkspaceTabs, props);
    },
  };
});

vi.mock("./lib/api", () => apiMocks);
vi.mock("./lib/oidc", () => oidcMocks);
vi.mock("./lib/storage", () => ({
  loadAuthState: vi.fn(() => ({ username: "operator.local", role: "inspector" })),
  saveAuthState: vi.fn(),
  clearOidcSession: vi.fn(),
}));

function resetApiMocks() {
  apiMocks.getAppStatus.mockReset();
  apiMocks.getCurrentIdentity.mockReset();
  apiMocks.correctCompanyProfile.mockReset();
  apiMocks.correctSiteProfile.mockReset();
  apiMocks.getAdminSystemStatus.mockReset();
  apiMocks.assessCapaCycle.mockReset();
  apiMocks.createCapaCycle.mockReset();
  apiMocks.createInspectionCase.mockReset();
  apiMocks.createChangeRequest.mockReset();
  apiMocks.createChangeRequestDetail.mockReset();
  apiMocks.issueChangeRequestBusinessEligibilitySuccessor.mockReset();
  apiMocks.issueChangeRequestCertificateSuccessor.mockReset();
  apiMocks.updateChangeRequest.mockReset();
  apiMocks.updateChangeRequestDetail.mockReset();
  apiMocks.upsertChangeApproval.mockReset();
  apiMocks.transitionChangeRequest.mockReset();
  apiMocks.getDashboardSummary.mockReset();
  apiMocks.searchFacilities.mockReset();
  apiMocks.getFacilityWorkspace.mockReset();
  apiMocks.getCaseDetail.mockReset();
  apiMocks.getCaseWorkspace.mockReset();
  apiMocks.getChangeRequestWorkspace.mockReset();
  apiMocks.upsertCaseApplication.mockReset();
  apiMocks.upsertCaseAssessment.mockReset();
  apiMocks.upsertEvaluationScope.mockReset();
  apiMocks.upsertInspectionPlan.mockReset();
  apiMocks.upsertInspectionOutcome.mockReset();
  apiMocks.upsertInspectionPeriodSegments.mockReset();
  apiMocks.createInspectionApprovalSubmission.mockReset();
  apiMocks.completeInspectionApprovalSubmission.mockReset();
  apiMocks.transitionCase.mockReset();
  apiMocks.listSiteGxpCertificates.mockReset();
  apiMocks.getGxpCertificateDetail.mockReset();
  apiMocks.promoteGxpCertificateCurrent.mockReset();
  apiMocks.upsertGxpCertificateLatestVersion.mockReset();
  apiMocks.issueGxpCertificate.mockReset();
  apiMocks.listSiteBusinessEligibilityCertificates.mockReset();
  apiMocks.getBusinessEligibilityDetail.mockReset();
  apiMocks.getGxpCertificateVersionHistory.mockReset();
  apiMocks.getBusinessEligibilityVersionHistory.mockReset();
  apiMocks.getBusinessEligibilityGxpSourceEvidence.mockReset();
  apiMocks.getGxpCertificateDocumentMetadata.mockReset();
  apiMocks.getBusinessEligibilityDocumentMetadata.mockReset();
  apiMocks.issueBusinessEligibility.mockReset();
  apiMocks.upsertBusinessEligibilityLatestVersion.mockReset();
  apiMocks.promoteBusinessEligibilityCurrent.mockReset();
  apiMocks.getDocumentDetail.mockReset();
  apiMocks.openCaseDocumentCurrentContent.mockReset();
  apiMocks.openCapaCycleDocumentCurrentContent.mockReset();
  apiMocks.openApprovalSubmissionDocumentCurrentContent.mockReset();
  apiMocks.getGenerationRun.mockReset();
  apiMocks.listCases.mockReset();
  apiMocks.listCompanies.mockReset();
  apiMocks.listSites.mockReset();
  apiMocks.prepareDocument.mockReset();
  apiMocks.getCaseInspectionPlanRuntimeReadiness.mockReset();
  apiMocks.getCaseQdKtReadiness.mockReset();
  apiMocks.getCaseQdKtReadiness.mockImplementation((caseId: string) => Promise.resolve({
    case_id: caseId, family_code: "INSPECTION_QD_KT", ready_to_render: false,
    decision_source_id: null, registered_site_id: null,
    blocked_reasons: ["QDKT_TYPED_RENDER_NOT_ENABLED"],
  }));
  apiMocks.getCaseQdKtCurrentTeam.mockReset();
  apiMocks.getCaseQdKtCurrentTeam.mockImplementation((caseId: string) => Promise.resolve({
    case_id: caseId, team_id: "current-team", team_revision: 1,
    source_kind: "CURRENT_CASE_TEAM", draft_snapshot_available: false,
    issued_team_confirmed: false, members: [],
  }));
  apiMocks.renderCaseInspectionPlan.mockReset();
  apiMocks.renderTemplateDocx.mockReset();
  apiMocks.submitCapaCycle.mockReset();
  apiMocks.updateCapaCycle.mockReset();

  apiMocks.getDashboardSummary.mockResolvedValue({
    total_facilities: 18,
    total_cases: 42,
    active_cases: 12,
    waiting_inspection: 4,
    waiting_certificate_decision: 3,
    active_certificates: 9,
    expiring_certificates_90_days: 2,
    incomplete_changes: 1,
    queue: [],
  });
  apiMocks.searchFacilities.mockResolvedValue({ items: [], total_count: 0, offset: 0, limit: 100 });
  apiMocks.getCurrentIdentity.mockResolvedValue({
    username: "operator.local",
    email: null,
    subject: null,
    role_codes: ["inspector"],
    permissions: ["case.view", "case.edit"],
  });
  apiMocks.getAdminSystemStatus.mockResolvedValue(buildStatus("header_stub", null));
  apiMocks.assessCapaCycle.mockResolvedValue(null);
  apiMocks.createCapaCycle.mockResolvedValue(null);
  apiMocks.createInspectionCase.mockResolvedValue(null);
  apiMocks.getCaseInspectionPlanRuntimeReadiness.mockResolvedValue({
    case_id: "case-1",
    family_code: "INSPECTION_KE_HOACH_KT",
    gxp_type: "GMP",
    canonical_input_status: "ready",
    template_binary_status: "ready",
    inspection_folder_status: "ready",
    ready_to_attempt_render: true,
    blocked_reasons: [],
  });
  apiMocks.createChangeRequest.mockResolvedValue(null);
  apiMocks.createChangeRequestDetail.mockResolvedValue(null);
  apiMocks.updateChangeRequest.mockResolvedValue(null);
  apiMocks.updateChangeRequestDetail.mockResolvedValue(null);
  apiMocks.upsertChangeApproval.mockResolvedValue(null);
  apiMocks.transitionChangeRequest.mockResolvedValue(null);
  apiMocks.getFacilityWorkspace.mockResolvedValue(null);
  apiMocks.getCaseDetail.mockResolvedValue(null);
  apiMocks.getCaseWorkspace.mockResolvedValue(null);
  apiMocks.getChangeRequestWorkspace.mockResolvedValue(null);
  apiMocks.upsertCaseApplication.mockResolvedValue(null);
  apiMocks.upsertCaseAssessment.mockResolvedValue(null);
  apiMocks.upsertEvaluationScope.mockResolvedValue(null);
  apiMocks.upsertInspectionPlan.mockResolvedValue(null);
  apiMocks.upsertInspectionOutcome.mockResolvedValue(null);
  apiMocks.upsertInspectionPeriodSegments.mockResolvedValue(null);
  apiMocks.createInspectionApprovalSubmission.mockResolvedValue(null);
  apiMocks.completeInspectionApprovalSubmission.mockResolvedValue(null);
  apiMocks.transitionCase.mockResolvedValue(null);
  apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [] });
  apiMocks.getGxpCertificateDetail.mockResolvedValue(null);
  apiMocks.promoteGxpCertificateCurrent.mockResolvedValue(null);
  apiMocks.upsertGxpCertificateLatestVersion.mockResolvedValue(null);
  apiMocks.issueGxpCertificate.mockResolvedValue(null);
  apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({ items: [], issue_readiness: null });
  apiMocks.getBusinessEligibilityDetail.mockResolvedValue(null);
  apiMocks.getGxpCertificateVersionHistory.mockImplementation((id: string) => Promise.resolve({ certificate_id: id, site_id: "site-1", case_id: null, certificate_type: "GMP", issuance_basis: "legacy_import", aggregate_latest_flag: true, latest_version_id: null, versions: [] }));
  apiMocks.getBusinessEligibilityVersionHistory.mockImplementation((id: string) => Promise.resolve({ business_eligibility_certificate_id: id, site_id: "site-1", company_id: "company-1", legacy_dkkd_id: null, aggregate_latest_flag: true, latest_version_id: null, latest_selection_method: "max_persisted_version_no", canonical_link_status: "stored_fk_only_not_validated", gxp_source_tokens_included: false, versions: [] }));
  apiMocks.getBusinessEligibilityGxpSourceEvidence.mockImplementation((id: string) => Promise.resolve({
    business_eligibility_certificate_id: id, legacy_dkkd_id: null, source_status: "legacy_identity_missing",
    evidence_kind: "original_excel_cells_source_only", canonical_links_included: false,
    source_workbook_sha256: null, source_sheet_name: null, source_row_number: null, groups: [],
  }));
  apiMocks.getGxpCertificateDocumentMetadata.mockImplementation((id: string) => Promise.resolve({
    owner_kind: "certificate", owner_id: id, metadata_status: "no_registered_document_metadata",
    binary_verified: false, original_signed_document_verified: false, documents: [],
  }));
  apiMocks.getBusinessEligibilityDocumentMetadata.mockImplementation((id: string) => Promise.resolve({
    owner_kind: "business_eligibility_certificate", owner_id: id, metadata_status: "no_registered_document_metadata",
    binary_verified: false, original_signed_document_verified: false, documents: [],
  }));
  apiMocks.issueBusinessEligibility.mockResolvedValue(null);
  apiMocks.upsertBusinessEligibilityLatestVersion.mockResolvedValue(null);
  apiMocks.promoteBusinessEligibilityCurrent.mockResolvedValue(null);
  apiMocks.getDocumentDetail.mockResolvedValue(null);
  apiMocks.openCaseDocumentCurrentContent.mockResolvedValue({
    blob: new Blob(["doc"]),
    contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    filename: "document.docx",
  });
  apiMocks.openCapaCycleDocumentCurrentContent.mockResolvedValue({
    blob: new Blob(["doc"]),
    contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    filename: "document.docx",
  });
  apiMocks.openApprovalSubmissionDocumentCurrentContent.mockResolvedValue({
    blob: new Blob(["doc"]),
    contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    filename: "document.docx",
  });
  apiMocks.getGenerationRun.mockResolvedValue(null);
  apiMocks.listCases.mockResolvedValue([]);
  apiMocks.listCompanies.mockResolvedValue([]);
  apiMocks.listSites.mockResolvedValue([]);
  apiMocks.submitCapaCycle.mockResolvedValue(null);
  apiMocks.updateCapaCycle.mockResolvedValue(null);
}

function resetOidcMocks() {
  oidcMocks.loadGoogleIdentityScript.mockReset();
  oidcMocks.decodeOidcCredential.mockReset();
  oidcMocks.isOidcSessionValid.mockReset();

  oidcMocks.loadGoogleIdentityScript.mockResolvedValue(undefined);
  oidcMocks.isOidcSessionValid.mockImplementation(() => false);
}

function buildStatus(authMode: "header_stub" | "google_oidc", oidcClientId: string | null) {
  return {
    auth_mode: authMode,
    auth: {
      mode: authMode,
      oidc_client_id: oidcClientId,
      allowed_email_domain: "qlcl-dav.cc",
    },
    deployment_platform: "compute_engine_vm",
    frontend_topology: "nginx_static_proxy",
    deployment: {
      git_sha: "abc123",
      git_short_sha: "abc123",
      branch: "main",
      image_uri: null,
      deployed_at_utc: null,
      cloud_run_service_name: null,
      db_name: "gxp_qlcl",
      db_user: "gxp_app",
    },
    phases: {
      phase3_status: "ready",
      phase4_status: "ready",
      phase5_status: "ready",
      phase6_status: "ready",
      phase7_status: "ready",
      current_projection_conflicts_status: "ready",
      current_projection_conflicts_unresolved_count: 0,
    },
  };
}

function buildSearchResult(overrides: Record<string, unknown> = {}): FacilitySearchResult {
  return {
    result_key: "site-1:GMP:A",
    site_id: "site-1",
    legacy_site_id: 101,
    facility_code: "1.1",
    context_code: "1.1A",
    result_grain: "production_line",
    gxp_type: "GMP",
    line_code: "A",
    production_line_id: "line-uuid-1",
    production_line_code: "A",
    production_line_identity_state: "canonical",
    facility_name: "Công ty cổ phần dược phẩm Trung ương I",
    company_name: "Công ty A",
    gxp_types: ["GMP"],
    certificate_scope_summary: "Dây chuyền viên nén A",
    province_name: "Hà Nội",
    last_inspection_on: "2026-08-01",
    current_state: "awaiting_certificate_decision",
    current_certificate_number: "GCN-001",
    current_certificate_expiry: "2026-12-31",
    ...overrides,
  } as FacilitySearchResult;
}

function deferredSearchPage() {
  let resolve!: (value: FacilitySearchPage) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<FacilitySearchPage>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, reject, resolve };
}

function buildWorkspace(overrides: Record<string, unknown> = {}) {
  return {
    summary: {
      context_key: "site-1:GMP:A",
      site_id: "site-1",
      legacy_site_id: 101,
      facility_code: "1.1",
      context_code: "1.1A",
      context_grain: "production_line",
      selected_line_code: "A",
      selected_production_line_id: "line-uuid-1",
      selected_production_line_code: "A",
      production_line_identity_state: "canonical",
      facility_name: "Nhà máy A",
      company_name: "Công ty A",
      company_legal_address: "123 Trụ sở chính",
      company_leader: "Rajesh Kamat, Tổng Giám đốc",
      company_foreign_investment: "Nhật Bản",
      assigned_specialist: "Hà Hoàng Phương",
      address: "KCN A",
      contact_information: "QA: 0903 000 000",
      professional_responsible_person: "Dược sĩ A",
      quality_assurance_person: "QA Lead B",
      facility_current_status: "Cơ sở dừng hoạt động từ 31/12/2020",
      province_name: "Hà Nội",
      gxp_types: ["GMP"],
      selected_gxp_type: "GMP",
      current_state: "awaiting_certificate_decision",
      primary_standard: "WHO-GMP",
      current_certificate_number: "GCN-001",
      current_certificate_issue_date: "2026-06-01",
      current_certificate_expiry: "2026-12-31",
      current_certificate_standard: "WHO-GMP",
      current_certificate_status: "active",
      certificate_scope_summary: "Dây chuyền viên nén A",
    },
    history: [
      {
        id: "case-1",
        source_type: "case",
        reference_code: "KT-2026-GMP-A",
        event_type: "Định kỳ",
        gxp_type: "GMP",
        standard: "WHO-GMP",
        occurred_on: "2026-08-05",
        state: "awaiting_certificate_decision",
      },
      {
        id: "change-1",
        source_type: "change_request",
        reference_code: "TD-01",
        event_type: "Thay đổi cơ sở",
        gxp_type: null,
        standard: "Đổi địa chỉ",
        occurred_on: "2026-08-06",
        state: "under_review",
      },
    ],
    action_readiness: [
      {
        action_key: "create_company",
        label: "Công ty mới",
        readiness_status: "missing_contract",
        detail: "Chưa có canonical backend write contract để tạo công ty mới.",
        required_permissions: [],
      },
      {
        action_key: "create_site",
        label: "Cơ sở mới",
        readiness_status: "missing_contract",
        detail: "Chưa có canonical backend write contract để tạo cơ sở mới.",
        required_permissions: [],
      },
      {
        action_key: "create_production_line",
        label: "Dây chuyền mới",
        readiness_status: "missing_contract",
        detail: "Chưa có canonical backend write contract để tạo dây chuyền sản xuất mới.",
        required_permissions: [],
      },
      {
        action_key: "create_reassessment_case",
        label: "Tái đánh giá",
        readiness_status: "missing_contract",
        detail: "Chưa có create contract owner-safe để tạo hồ sơ tái đánh giá mới cho ngữ cảnh GMP.",
        required_permissions: [],
      },
      {
        action_key: "create_change_request",
        label: "Thay đổi",
        readiness_status: "missing_contract",
        detail: "Change request hiện mới có canonical read model; chưa có authenticated write contract để tạo mới.",
        required_permissions: [],
      },
    ],
    ...overrides,
  };
}

function buildCaseWorkspace(overrides: Record<string, unknown> = {}) {
  return {
    case_summary: {
      id: "case-1",
      row_version: 8,
      legacy_inspection_id: 1,
      legacy_inspection_code: "KT-2026-GMP-A",
      site_id: "site-1",
      facility_name: "Nhà máy A",
      company_name: "Công ty A",
      gxp_type: "GMP",
      scope_code: "A",
      applicable_standard: "WHO-GMP",
      inspection_type: "Tái",
      state: "awaiting_certificate_decision",
      opened_year: 2026,
    },
    application: {
      row_version: 4,
      submitted_on: "2026-01-15T00:00:00Z",
      dossier_code: "HS-001",
      dossier_reference: "QĐ-TN-01",
      applicant_name: "Nguyễn Văn A",
      assigned_specialist: "Hà Hoàng Phương",
      assigned_specialist_source: "company_master",
    },
    inspection: {
      plan_row_version: 3,
      plan_decision_reference: "QĐ-KT-01",
      plan_decision_date: "2026-08-01",
      decision_document_hint: null,
      plan_start_on: null,
      plan_end_on: null,
      planning_sheet_name: null,
      outcome_row_version: 6,
      outcome_edit_readiness: { action_key: "edit_inspection_outcome", label: "Sửa kết quả kiểm tra", available: true, reason_code: null, required_permissions: ["inspection.edit"], expected_version: 6 },
      inspected_on: "2026-08-05",
      inspected_to_on: "2026-08-06",
      inspection_period_state: "KNOWN",
      inspection_period_segments: [],
      inspection_period_edit_readiness: { action_key: "edit_inspection_period", label: "Sửa các đợt kiểm tra", available: true, reason_code: null, required_permissions: ["inspection.edit"], expected_version: 6, mode: "replace" },
      executed_on: "2026-08-06T09:30:00Z",
      outcome_decision_reference_compatibility: "QĐ-KT-01",
      bbkt_reference: "BBKT-01",
      outcome_result: "Đạt WHO-GMP dây chuyền A",
      team_display_text: null,
    },
    remediation: {
      cycles: [],
    },
    processing: {
      row_version: 2,
      assessed_on: "2026-08-08T00:00:00Z",
      assessor_name: "Chuyên viên B",
      assessment_result: "Đề xuất cấp chứng nhận",
      notes: null,
      events: [
        {
          event_type: "application_submitted",
          occurred_at: "2026-01-15T00:00:00Z",
          payload: "HS-001",
        },
        {
          event_type: "inspection_executed",
          occurred_at: "2026-08-06T09:30:00Z",
          payload: "QĐ-KT-01",
        },
      ],
    },
    documents: {
      items: [
        {
          checklist_key: "case:case-1:INSPECTION_QD_KT",
          label: "Quyết định kiểm tra",
          family_code: "INSPECTION_QD_KT",
          parent_scope: "case",
          parent_id: "case-1",
          status: "missing",
          document_id: null,
          document_type_code: null,
          title: null,
          original_filename: null,
          issued_on: null,
          available_variant_types: [],
          detail_available: false,
        },
        {
          checklist_key: "case:case-1:CERTIFICATE_DECISION",
          label: "Quyết định cấp CC",
          family_code: "CERTIFICATE_DECISION",
          parent_scope: "case",
          parent_id: "case-1",
          status: "available",
          document_id: "doc-cert-decision",
          document_type_code: "CERTIFICATE_DECISION",
          title: "Certificate Decision",
          original_filename: "8 qd cap cc GMP.docx",
          issued_on: "2026-08-09T00:00:00Z",
          available_variant_types: ["editable_docx"],
          detail_available: true,
        },
      ],
    },
    contextual_document_actions: [
      {
        checklist_key: "case:case-1:INSPECTION_QD_KT",
        label: "Quyết định kiểm tra",
        family_code: "INSPECTION_QD_KT",
        workflow_step: "Kiểm tra",
        parent_scope: "case",
        parent_id: "case-1",
        status: "missing",
        document_id: null,
        document_type_code: null,
        title: null,
        original_filename: null,
        issued_on: null,
        available_variant_types: [],
        detail_available: false,
        actions: [
          { action_key: "open", label: "Mở", available: false, disabled_reason: "Chưa có tài liệu để mở.", required_permissions: ["document.read"] },
          { action_key: "create", label: "Tạo", available: false, disabled_reason: "Thiếu contract input nghiệp vụ typed theo ngữ cảnh; không hiển thị thao tác tạo generic.", required_permissions: ["document.write"] },
          { action_key: "history", label: "Lịch sử", available: false, disabled_reason: "Chưa có lịch sử tài liệu để xem.", required_permissions: ["document.read"] },
        ],
      },
      {
        checklist_key: "case:case-1:CERTIFICATE_DECISION",
        label: "Quyết định cấp CC",
        family_code: "CERTIFICATE_DECISION",
        workflow_step: "Xử lý",
        parent_scope: "case",
        parent_id: "case-1",
        status: "available",
        document_id: "doc-cert-decision",
        document_type_code: "CERTIFICATE_DECISION",
        title: "Certificate Decision",
        original_filename: "8 qd cap cc GMP.docx",
        issued_on: "2026-08-09T00:00:00Z",
        available_variant_types: ["editable_docx"],
        detail_available: true,
        actions: [
          { action_key: "open", label: "Mở", available: true, disabled_reason: null, required_permissions: ["document.read"] },
          { action_key: "create", label: "Tạo", available: false, disabled_reason: "Thiếu contract input nghiệp vụ typed theo ngữ cảnh; không hiển thị thao tác tạo generic.", required_permissions: ["document.write"] },
          { action_key: "history", label: "Lịch sử", available: true, disabled_reason: null, required_permissions: ["document.read"] },
        ],
      },
    ],
    linked_gxp_certificates: [
      {
        certificate_id: "cert-a-new",
        site_id: "site-1",
        case_id: "case-1",
        certificate_type: "GMP",
        line_code: "A",
        issuance_basis: "inspection_case",
        latest_flag: true,
        certificate_number: "195/GCN-QLD",
        issue_date: "2025-04-17",
        expiry_date: "2027-04-17",
        applicable_standard: "WHO-GMP",
        issuing_authority: "Cục Quản lý Dược Việt Nam",
        status: "active",
        facility_name: "Nhà máy A",
        address: "KCN A",
        company_name: "Công ty A",
        company_legal_address: "123 Trụ sở chính",
        scope_summary: "Thuốc không vô trùng",
        limitation_text: null,
        source_description: "Đợt kiểm tra GMP ngày 10-01-2025",
      },
    ],
    linked_business_eligibility_certificates: [],
    ...overrides,
  };
}

function buildKhktDocument(caseId = "case-1", actionOverrides: Record<string, unknown> = {}) {
  return {
    checklist_key: `case:${caseId}:INSPECTION_KE_HOACH_KT`,
    label: "Kế hoạch kiểm tra",
    family_code: "INSPECTION_KE_HOACH_KT",
    workflow_step: "Kiểm tra",
    parent_scope: "case",
    parent_id: caseId,
    status: "missing",
    document_id: null,
    document_type_code: null,
    title: null,
    original_filename: null,
    issued_on: null,
    available_variant_types: [],
    detail_available: false,
    actions: [{
      action_key: "create",
      label: "Tạo",
      available: true,
      disabled_reason: null,
      required_permissions: ["document.write"],
      family_code: "INSPECTION_KE_HOACH_KT",
      parent_scope: "case",
      parent_id: caseId,
      create_endpoint: `/cases/${caseId}/documents/inspection-ke-hoach-kt/render`,
      create_http_method: "POST",
      create_input_readiness: "CANONICAL_INPUT_READY",
      create_input_blocked_reason: null,
      ...actionOverrides,
    }],
  };
}

function buildKhktReadiness(caseId = "case-1", overrides: Record<string, unknown> = {}) {
  return {
    case_id: caseId,
    family_code: "INSPECTION_KE_HOACH_KT",
    gxp_type: "GMP",
    canonical_input_status: "ready",
    template_binary_status: "ready",
    inspection_folder_status: "ready",
    ready_to_attempt_render: true,
    blocked_reasons: [],
    ...overrides,
  };
}

function buildRemediationCycle(overrides: Record<string, unknown> = {}) {
  return {
    capa_cycle_id: "capa-1",
    row_version: 1,
    round_no: 1,
    requested_on: "2026-08-07",
    submitted_on: null,
    assessed_on: null,
    assessor_name: null,
    result: null,
    status: "requested",
    notes: "Thiếu bằng chứng vệ sinh",
    ...overrides,
  };
}

function buildCapaAction(
  action_key: string,
  available: boolean,
  options: { expected_version?: number | null; reason_code?: string | null; required_permissions?: string[] } = {},
) {
  return {
    action_key,
    label: action_key,
    available,
    reason_code: available ? null : options.reason_code ?? "missing_permission",
    required_permissions: options.required_permissions ?? [action_key === "assess_capa_cycle" ? "capa.assess" : "capa.edit"],
    expected_version: options.expected_version ?? null,
  };
}

function buildCapaActions(...actions: ReturnType<typeof buildCapaAction>[]) {
  return actions;
}

function buildChangeRequestWorkspace(overrides: Record<string, unknown> = {}) {
  return {
    id: "change-1",
    row_version: 4,
    legacy_change_request_id: 1,
    site_id: "site-1",
    facility_name: "Nhà máy A",
    company_name: "Công ty A",
    scope_label: "Đổi địa chỉ",
    description: "Điều chỉnh địa chỉ kho bảo quản",
    submitted_on: "2026-08-06",
    requester_name: "Phòng QA",
    state: "under_review",
    handled_on: "2026-08-07",
    handled_by_name: "Hà Hoàng Phương",
    result_label: "Đang thẩm tra hồ sơ thay đổi",
    effective_on: null,
    approval_reference: null,
    affected_artifacts: [
      {
        link_id: "affected-cert-1",
        artifact_kind: "certificate",
        artifact_id: "cert-current-1",
        source_affected_artifact_id: null,
      },
      {
        link_id: "affected-dkkd-1",
        artifact_kind: "business_eligibility_certificate",
        artifact_id: "dkkd-current-1",
        source_affected_artifact_id: null,
      },
    ],
    issued_artifacts: [
      {
        link_id: "issued-cert-1",
        artifact_kind: "certificate",
        artifact_id: "cert-successor-1",
        source_affected_artifact_id: "affected-cert-1",
      },
      {
        link_id: "issued-dkkd-1",
        artifact_kind: "business_eligibility_certificate",
        artifact_id: "dkkd-successor-1",
        source_affected_artifact_id: "affected-dkkd-1",
      },
    ],
    documents: {
      items: [
        {
          checklist_key: "change_request:change-1:NAME_ADDRESS_CHANGE_LETTER",
          label: "Đổi tên, địa chỉ",
          family_code: "NAME_ADDRESS_CHANGE_LETTER",
          parent_scope: "change_request",
          parent_id: "change-1",
          status: "available",
          document_id: "doc-change-1",
          document_type_code: "NAME_ADDRESS_CHANGE_LETTER",
          title: "Đổi tên, địa chỉ",
          original_filename: "doi-ten-dia-chi.docx",
          issued_on: "2026-08-08T00:00:00Z",
          available_variant_types: ["editable_docx"],
          detail_available: true,
        },
        {
          checklist_key: "change_request:change-1:CONSENT_CHANGE_LETTER",
          label: "CV đồng ý thay đổi",
          family_code: "CONSENT_CHANGE_LETTER",
          parent_scope: "change_request",
          parent_id: "change-1",
          status: "missing",
          document_id: null,
          document_type_code: null,
          title: null,
          original_filename: null,
          issued_on: null,
          available_variant_types: [],
          detail_available: false,
        },
      ],
    },
    details: [
      {
        change_detail_id: "change-detail-1",
        legacy_change_detail_id: 101,
        classification_id: 1,
        classification_label: "Đổi địa chỉ",
        approval_status: null,
        old_value: "Địa chỉ cũ",
        new_value: "Địa chỉ mới",
        note: null,
      },
    ],
    action_readiness: [
      { action_key: "edit_change_request", label: "Sửa đề nghị", available: true, reason_code: null, required_permissions: ["change_request.edit"], expected_version: 4, target_state: null },
      { action_key: "add_change_detail", label: "Thêm chi tiết", available: true, reason_code: null, required_permissions: ["change_request.edit"], expected_version: 4, target_state: null },
      { action_key: "edit_change_detail", label: "Sửa chi tiết", available: true, reason_code: null, required_permissions: ["change_request.edit"], expected_version: 4, target_state: null },
      { action_key: "edit_change_approval", label: "Cập nhật xử lý", available: true, reason_code: null, required_permissions: ["change_request.approve"], expected_version: 4, target_state: null },
      { action_key: "issue_certificate_successor:affected-cert-1", label: "Tạo GCN điều chỉnh", available: true, reason_code: null, required_permissions: ["change_request.edit", "certificate.issue"], expected_version: 4, target_state: null, source_affected_artifact_id: "affected-cert-1" },
      { action_key: "issue_business_eligibility_successor:affected-dkkd-1", label: "Tạo GCN ĐĐK điều chỉnh", available: true, reason_code: null, required_permissions: ["change_request.edit", "certificate.issue"], expected_version: 4, target_state: null, source_affected_artifact_id: "affected-dkkd-1" },
      { action_key: "edit_issued_certificate:issued-cert-1", label: "Cập nhật chứng nhận", available: true, reason_code: null, required_permissions: ["certificate.edit"], expected_version: 11, target_state: null, source_affected_artifact_id: "affected-cert-1", issued_artifact_link_id: "issued-cert-1", target_artifact_kind: "certificate", target_artifact_id: "cert-successor-1" },
      { action_key: "promote_issued_certificate:issued-cert-1", label: "Đặt làm chứng nhận hiện hành", available: true, reason_code: null, required_permissions: ["certificate.approve"], expected_version: 11, target_state: null, source_affected_artifact_id: "affected-cert-1", issued_artifact_link_id: "issued-cert-1", target_artifact_kind: "certificate", target_artifact_id: "cert-successor-1" },
      { action_key: "edit_issued_business_eligibility:issued-dkkd-1", label: "Cập nhật GCN đủ điều kiện", available: true, reason_code: null, required_permissions: ["certificate.edit"], expected_version: 13, target_state: null, source_affected_artifact_id: "affected-dkkd-1", issued_artifact_link_id: "issued-dkkd-1", target_artifact_kind: "business_eligibility_certificate", target_artifact_id: "dkkd-successor-1" },
      { action_key: "promote_issued_business_eligibility:issued-dkkd-1", label: "Đặt làm GCN đủ điều kiện hiện hành", available: true, reason_code: null, required_permissions: ["certificate.approve"], expected_version: 13, target_state: null, source_affected_artifact_id: "affected-dkkd-1", issued_artifact_link_id: "issued-dkkd-1", target_artifact_kind: "business_eligibility_certificate", target_artifact_id: "dkkd-successor-1" },
      { action_key: "transition_change_request:accepted", label: "Chấp nhận", available: true, reason_code: null, required_permissions: ["change_request.approve"], expected_version: 4, target_state: "accepted" },
      { action_key: "transition_change_request:rejected", label: "Từ chối", available: true, reason_code: null, required_permissions: ["change_request.approve"], expected_version: 4, target_state: "rejected" },
    ],
    ...overrides,
  };
}

function buildApiError(message: string, status: number) {
  const error = new Error(message) as Error & { status: number };
  error.status = status;
  return error;
}

function renderApp(initialEntries: Array<string | { pathname: string; search?: string; state?: unknown }> = ["/"]) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <App />
    </MemoryRouter>,
  );
}

async function renderOidcSearch(route = "/search") {
  apiMocks.getAppStatus.mockResolvedValue(buildStatus("google_oidc", "client-id.apps.googleusercontent.com"));
  oidcMocks.isOidcSessionValid.mockReturnValue(true);
  oidcMocks.decodeOidcCredential.mockImplementation((credential: string) => ({
    token: credential,
    email: `${credential}@example.test`,
    name: credential,
    subject: credential,
    expires_at_epoch_seconds: 4_102_444_800,
  }));
  const rendered = renderApp([route]);
  await waitFor(() => expect(window.google?.accounts?.id?.initialize).toHaveBeenCalledOnce());
  const credentialCallback = (
    vi.mocked(window.google!.accounts!.id!.initialize).mock.calls[0][0].callback
  ) as (response: { credential?: string }) => void;
  return { ...rendered, credentialCallback };
}

// Editor state is an external Case session: activation must include React's
// commit/subscription work before synchronous DOM/value assertions run.
async function activateInlineEditor(name: string) {
  await act(async () => {
    fireEvent.doubleClick(screen.getByRole("button", { name }));
  });
}

async function flushSearchUrlSync() {
  // SearchPage deliberately defers state -> URL ownership by one microtask so
  // a sibling navigation committed in the same turn wins. Keep that boundary
  // inside React's test transaction before assertions or cleanup continue.
  await act(async () => {
    await new Promise<void>((resolve) => queueMicrotask(resolve));
  });
}

function SearchRouteNavigator({ to }: { to: string }) {
  const navigate = useNavigate();
  const location = useLocation();
  return <>
    <button onClick={() => navigate(to)} type="button">Đi tới ngữ cảnh khác</button>
    <button onClick={() => navigate(-1)} type="button">Quay lại ngữ cảnh trước</button>
    <button onClick={() => navigate(1)} type="button">Tới ngữ cảnh tiếp theo</button>
    <output data-testid="route-location">{location.search}</output>
  </>;
}

function NavigateOnInitialHistoryCommit({ to }: { to: string }) {
  const navigate = useNavigate();
  useLayoutEffect(() => {
    let navigated = false;
    contextCommit.observe.mockImplementation(() => {
      if (!navigated && document.querySelector(".history-table")) {
        navigated = true;
        navigate(to);
      }
    });
    return () => { contextCommit.observe.mockReset(); };
  }, [navigate, to]);
  return null;
}

describe("App Slice A.4 search workspace", () => {
  it("opens the full selected facility text without changing selection or requesting data and supports skip navigation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    const name = "Cơ sở " + "tên hợp lệ dài ".repeat(16);
    const scope = "Thuốc không vô trùng. " + "Phạm vi sản xuất dài. ".repeat(25);
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ facility_name: name, certificate_scope_summary: scope })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    renderApp(["/search"]);
    const rail = await screen.findByRole("complementary", { name: "Thao tác và thông tin cơ sở" });
    const disclosure = await within(rail).findByText("Tên và phạm vi đầy đủ");
    const reads = apiMocks.searchFacilities.mock.calls.length;
    expect(disclosure.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(disclosure);
    expect(within(rail).getByText(name.trim())).toBeVisible();
    expect(within(rail).getByText(scope.trim())).toBeVisible();
    expect(screen.getByRole("row", { name: /1.1A/ })).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(reads);
    fireEvent.click(screen.getByRole("link", { name: "Đến nội dung chính" }));
    expect(screen.getByRole("main")).toHaveFocus();
    await flushSearchUrlSync();
  });
  it("opens Site profile correction for case.edit and updates the current Facility from canonical readback", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const canonical = { id: "site-1", legacy_site_id: 1, company_id: "company-1", site_name: "Cơ sở canonical",
      site_address: "Địa chỉ cũ", site_name_en: null, site_address_en: null, province_name: null, short_name: null };
    apiMocks.getSite.mockResolvedValueOnce(canonical).mockResolvedValueOnce({ ...canonical, site_name: "Cơ sở đã cập nhật" });
    apiMocks.correctSiteProfile.mockResolvedValueOnce({ ...canonical, site_name: "Tên từ PATCH", audit_event_id: "audit-app" });
    renderApp(["/search?gxp_type=GMP&facility_tab=Thông+tin+chung"]);
    fireEvent.click(await screen.findByRole("button", { name: "Sửa thông tin Cơ sở" }));
    await screen.findByLabelText("Lý do hiệu chỉnh");
    const editor = screen.getByRole("region", { name: "Hiệu chỉnh hồ sơ Cơ sở" });
    fireEvent.change(within(editor).getByLabelText("Tên cơ sở"), { target: { value: "Cơ sở đã cập nhật" } });
    fireEvent.change(within(editor).getByLabelText("Lý do hiệu chỉnh"), { target: { value: "Sửa lỗi hồ sơ" } });
    fireEvent.click(within(editor).getByRole("button", { name: "Lưu thay đổi" }));
    expect(await screen.findByRole("row", { name: /Cơ sở đã cập nhật/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Mã audit: audit-app")).toBeInTheDocument();
    expect(screen.queryByText("Tên từ PATCH")).not.toBeInTheDocument();
    expect(apiMocks.correctSiteProfile).toHaveBeenCalledOnce();
    expect(apiMocks.getSite).toHaveBeenCalledTimes(2);
    await flushSearchUrlSync();
  });

  it("keeps Company and Site profile correction unavailable without case.edit", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.getCurrentIdentity.mockResolvedValue({
      username: "reader.local", email: null, subject: null, role_codes: ["reader"], permissions: ["case.view"],
    });
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    renderApp(["/search?gxp_type=GMP&facility_tab=Thông+tin+chung"]);
    await screen.findByRole("region", { name: "Thông tin về cơ sở và công ty" });
    expect(screen.queryByRole("button", { name: /Sửa thông tin (Cơ sở|Công ty)/ })).not.toBeInTheDocument();
    expect(apiMocks.correctCompanyProfile).not.toHaveBeenCalled();
    expect(apiMocks.correctSiteProfile).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });

  it("preserves the unknown profile correction draft on browser history without PATCH replay", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getSite.mockResolvedValueOnce({ id: "site-1", legacy_site_id: 1, company_id: "company-1", site_name: "Cơ sở canonical",
      site_address: "Địa chỉ cũ", site_name_en: null, site_address_en: null, province_name: null, short_name: null });
    apiMocks.correctSiteProfile.mockRejectedValueOnce(new TypeError("Synthetic timeout"));
    render(<MemoryRouter initialEntries={["/search?gxp_type=GMP&facility_tab=Thông+tin+chung"]}>
      <SearchRouteNavigator to="/" /><App />
    </MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "Sửa thông tin Cơ sở" }));
    await screen.findByLabelText("Lý do hiệu chỉnh");
    const editor = screen.getByRole("region", { name: "Hiệu chỉnh hồ sơ Cơ sở" });
    fireEvent.change(within(editor).getByLabelText("Tên cơ sở"), { target: { value: "Bản nháp cần đối chiếu" } });
    fireEvent.change(within(editor).getByLabelText("Lý do hiệu chỉnh"), { target: { value: "Lý do" } });
    fireEvent.click(within(editor).getByRole("button", { name: "Lưu thay đổi" }));
    expect(await within(editor).findByRole("alert")).toHaveTextContent("Chưa xác định");
    await flushSearchUrlSync();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Đi tới ngữ cảnh khác" })); });
    expect(screen.queryByRole("region", { name: "Hiệu chỉnh hồ sơ Cơ sở" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Quay lại ngữ cảnh trước" }));
    fireEvent.click(await screen.findByRole("button", { name: "Sửa thông tin Cơ sở" }));
    expect(await screen.findByDisplayValue("Bản nháp cần đối chiếu")).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Tới ngữ cảnh tiếp theo" })); });
    expect(screen.queryByRole("region", { name: "Hiệu chỉnh hồ sơ Cơ sở" })).not.toBeInTheDocument();
    expect(apiMocks.correctSiteProfile).toHaveBeenCalledOnce();
  });

  it("guides an operator to the canonical final evaluation without a mutation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...value, inspection: { ...value.inspection, final_evaluation: null, final_evaluation_readiness: { action_key: "finalize_inspection_outcome", label: "Chốt đánh giá cuối cùng", available: true, reason_code: null, required_permissions: ["inspection.edit"], expected_version: 6 } } });
    renderApp(["/search?gxp_type=GMP&result_key=site-1%3AGMP%3AA&history_id=case-1&event_tab=Kh%E1%BA%AFc+ph%E1%BB%A5c"]);
    const guidance = await screen.findByRole("region", { name: "Bước xử lý tiếp theo" });
    const reads = apiMocks.getCaseWorkspace.mock.calls.length;
    fireEvent.click(within(guidance).getByText(/^Thao tác hồ sơ ·/));
    fireEvent.click(within(guidance).getByRole("button", { name: "Đến: Chốt đánh giá cuối cùng" }));
    expect(await screen.findByRole("region", { name: "Khu vực đánh giá cuối cùng" })).toHaveFocus();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(reads);
    expect(apiMocks.finalizeInspectionOutcome).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });
  it("focuses the existing plan editor region from backend stage readiness", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...buildCaseWorkspace(), stage_edit_actions: [{ action_key: "edit_inspection_plan", label: "Cập nhật kế hoạch kiểm tra", available: true, reason_code: null, required_permissions: ["inspection.edit"], expected_version: null }] });
    renderApp(["/search?gxp_type=GMP&result_key=site-1%3AGMP%3AA&history_id=case-1&event_tab=H%E1%BB%93+s%C6%A1"]);
    const guidance = await screen.findByRole("region", { name: "Bước xử lý tiếp theo" });
    await flushSearchUrlSync();
    fireEvent.click(within(guidance).getByText(/^Thao tác hồ sơ ·/));
    fireEvent.click(within(guidance).getByRole("button", { name: "Đến: Cập nhật kế hoạch kiểm tra" }));
    expect(await screen.findByRole("region", { name: "Khu vực kế hoạch kiểm tra" })).toHaveFocus();
    expect(apiMocks.upsertInspectionPlan).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });
  it("keeps the verified Case and marks master stale if canonical refresh fails", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValueOnce({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 }).mockRejectedValueOnce(new Error("search unavailable"));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const initial = buildCaseWorkspace({ transition_actions: [{ action_key: "transition:closed", label: "closed", target_state: "closed", available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"] }] });
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(initial).mockResolvedValue({ ...initial, case_summary: { ...initial.case_summary, state: "closed" }, transition_actions: [] });
    const { container } = renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Chuyển: Đã đóng hồ sơ" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Danh sách cơ sở chưa được đồng bộ");
    expect(container.querySelector(".facility-table tbody tr.selected")).toHaveTextContent("Chờ cấp chứng nhận");
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
  });
  it("removes a transitioned row that no longer matches the canonical search", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValueOnce({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 }).mockResolvedValueOnce({ items: [], total_count: 0, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const initial = buildCaseWorkspace({ transition_actions: [{ action_key: "transition:closed", label: "closed", target_state: "closed", available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"] }] });
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(initial).mockResolvedValue({ ...initial, case_summary: { ...initial.case_summary, state: "closed" }, transition_actions: [] });
    const { container } = renderApp(["/search?case_state=awaiting_certificate_decision"]);
    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Chuyển: Đã đóng hồ sơ" }));
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(container.querySelector(".facility-table tbody tr.selected")).toBeNull());
    expect(apiMocks.searchFacilities.mock.calls[1][0].case_state).toEqual(["awaiting_certificate_decision"]);
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
  });
  it.each([false, true])("does not commit a late master refresh after selecting another Case (return to A: %s)", async (returnToA) => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "planned" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    const pending = deferredSearchPage();
    apiMocks.searchFacilities.mockResolvedValueOnce({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 }).mockReturnValueOnce(pending.promise);
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({
      case_summary: { ...buildCaseWorkspace().case_summary, id },
      transition_actions: [{ action_key: "transition-test", label: "Transition test", target_state: "planned", available: true, expected_version: 8, reason_code: null, required_permissions: [] }],
    }));
    const { container } = renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Transition test" }));
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-B"));
    if (returnToA) {
      fireEvent.click(screen.getByRole("row", { name: /Case A/ }));
      await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-A"));
    }
    await act(async () => pending.resolve({ items: [buildSearchResult({ current_state: "closed" })], total_count: 1, offset: 0, limit: 100 }));
    expect(screen.getByRole("row", { name: returnToA ? /Case A/ : /Case B/ })).toHaveAttribute("aria-selected", "true");
    expect(container.querySelector(".facility-table tbody tr.selected")).toHaveTextContent("Chờ cấp chứng nhận");
    expect(await screen.findByRole("alert")).toHaveTextContent("chưa được đồng bộ");
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
  });
  it("refreshes every loaded search page after a verified transition", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    const firstPage = Array.from({ length: 100 }, (_, i) => buildSearchResult(i === 0 ? {} : { result_key: `other-${i}`, site_id: `site-${i}` }));
    const lastPage = [buildSearchResult({ result_key: "other-100", site_id: "site-100" })];
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: firstPage, total_count: 101, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: lastPage, total_count: 101, offset: 100, limit: 100 })
      .mockResolvedValueOnce({ items: [buildSearchResult({ current_state: "closed" }), ...firstPage.slice(1)], total_count: 101, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: lastPage, total_count: 101, offset: 100, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const initial = buildCaseWorkspace({ transition_actions: [{ action_key: "transition:closed", label: "closed", target_state: "closed", available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"] }] });
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(initial).mockResolvedValue({ ...initial, case_summary: { ...initial.case_summary, state: "closed" }, transition_actions: [] });
    const { container } = renderApp(["/search"]);
    const scroll = await screen.findByTestId("facility-table-scroll");
    await waitFor(() => expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull());
    Object.defineProperties(scroll, { scrollHeight: { configurable: true, value: 400 }, clientHeight: { configurable: true, value: 200 }, scrollTop: { configurable: true, value: 200 } });
    fireEvent.scroll(scroll);
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(container.querySelectorAll(".facility-table tbody tr")).toHaveLength(101));
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Chuyển: Đã đóng hồ sơ" }));
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(4));
    await waitFor(() => expect(container.querySelector(".facility-table tbody tr.selected")).toHaveTextContent("Đã đóng hồ sơ"));
    expect(container.querySelectorAll(".facility-table tbody tr")).toHaveLength(101);
    expect(apiMocks.searchFacilities.mock.calls[3][0].offset).toBe(100);
  });
  it("returns from CAPA to the backend-ready final evaluation without a write or extra read", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...value, inspection: { ...value.inspection, final_evaluation: null, final_evaluation_readiness: { action_key: "finalize_inspection_outcome", label: "Chốt đánh giá cuối cùng", available: true, reason_code: null, required_permissions: ["inspection.edit"], expected_version: 6 } } });
    renderApp(["/search?gxp_type=GMP&result_key=site-1%3AGMP%3AA&history_id=case-1"]);
    const capaTab = await screen.findByRole("button", { name: "Báo cáo khắc phục" });
    await act(async () => { fireEvent.click(capaTab); });
    const link = await screen.findByRole("button", { name: "Đến đánh giá cuối cùng" });
    const reads = apiMocks.getCaseWorkspace.mock.calls.length;
    await act(async () => { fireEvent.click(link); });
    expect(await screen.findByRole("region", { name: "Khu vực đánh giá cuối cùng" })).toHaveFocus();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(reads);
    expect(apiMocks.finalizeInspectionOutcome).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });
  it("offers navigation to the backend transition owner from the certificate step without mutating", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace({ transition_actions: [{ action_key: "transition:closed", label: "closed", target_state: "closed", available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"] }] });
    apiMocks.getCaseWorkspace.mockResolvedValue(value);
    renderApp(["/search?gxp_type=GMP&result_key=site-1%3AGMP%3AA&history_id=case-1&event_tab=Ch%E1%BB%A9ng+nh%E1%BA%ADn+GxP"]);
    const link = await screen.findByRole("button", { name: "Xem chuyển trạng thái hồ sơ" });
    const requests = apiMocks.getCaseWorkspace.mock.calls.length;
    await act(async () => { fireEvent.click(link); });
    expect(await screen.findByRole("region", { name: "Chuyển trạng thái hồ sơ" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Chuyển: Đã đóng hồ sơ" })).toBeEnabled();
    expect(apiMocks.transitionCase).not.toHaveBeenCalled();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(requests);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" })); });
    fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
    fireEvent.change(screen.getByLabelText("Mã hồ sơ", { exact: true }), { target: { value: "Nháp chưa lưu" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Xem chuyển trạng thái hồ sơ" })); });
    expect(await screen.findByRole("region", { name: "Chuyển trạng thái hồ sơ" })).toHaveFocus();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" })); });
    expect(screen.getByLabelText("Mã hồ sơ", { exact: true })).toHaveValue("Nháp chưa lưu");
    expect(apiMocks.upsertCaseApplication).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });
  it("preserves the verified Case report and queue return through canonical resolution", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...value, case_summary: { ...value.case_summary, production_line_id: "line-uuid-1", production_line_code: "A", production_line_identity_state: "canonical" } });
    render(<MemoryRouter initialEntries={[{ pathname: "/cases/case-1", search: "?return_queue=inspection", state: { caseReportReturn: "/workflow?queue=inspection&state=planned&offset=100" } }]}><App /></MemoryRouter>);
    const report = await screen.findByRole("link", { name: "Mở lại báo cáo hồ sơ (tab mới)" });
    expect(report).toHaveAttribute("href", "/workflow?queue=inspection&state=planned&offset=100");
    expect(report).toHaveAttribute("target", "_blank");
    expect(screen.getByRole("link", { name: "Quay lại hàng đợi" })).toHaveAttribute("href", "/workflow?queue=inspection&state=planned&offset=100");
  });
  it("opens the verified contextual document slot without loading or opening a binary", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...value, case_summary: { ...value.case_summary,
      production_line_id: "line-uuid-1", production_line_code: "A", production_line_identity_state: "canonical" } });
    renderApp(["/search?site_id=site-1&gxp_type=GMP&context_gxp=GMP&production_line_id=line-uuid-1&line_code=A&history_id=case-1&document_key=case%3Acase-1%3ACERTIFICATE_DECISION&document_id=doc-cert-decision&document_parent_scope=case&document_parent_id=case-1"]);
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalled());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: "Chọn Quyết định cấp CC" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Xử lý tiếp" })).toHaveAttribute("aria-current", "step");
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();
    expect(apiMocks.openCaseDocumentCurrentContent).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Mở danh mục tài liệu (tab mới)" })).toHaveAttribute("href", "/documents/cases/case-1");
  });
  it("does not apply an intent after a document ID is replaced in the same slot", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...value, case_summary: { ...value.case_summary,
      production_line_id: "line-uuid-1", production_line_code: "A", production_line_identity_state: "canonical" } });
    renderApp(["/search?site_id=site-1&gxp_type=GMP&context_gxp=GMP&production_line_id=line-uuid-1&line_code=A&history_id=case-1&document_key=case%3Acase-1%3ACERTIFICATE_DECISION&document_id=obsolete&document_parent_scope=case&document_parent_id=case-1"]);
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: "Hồ sơ đăng ký" })).toHaveAttribute("aria-current", "step");
    expect(screen.queryByRole("button", { name: "Chọn Quyết định cấp CC" })).not.toBeInTheDocument();
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();
  });
  it("opens the exact verified CAPA cycle instead of selecting the newest cycle", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const value = buildCaseWorkspace();
    const item = { ...value.documents.items[0], checklist_key: "capa_cycle:capa-1:REPORT", label: "Tài liệu CAPA một", family_code: "CAPA_REPORT", parent_scope: "capa_cycle", parent_id: "capa-1", status: "missing", document_id: null };
    const action = { ...item, workflow_step: "Khắc phục", actions: [{ action_key: "create", label: "Tạo", available: true, disabled_reason: null, required_permissions: [] }] };
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...value, case_summary: { ...value.case_summary,
      production_line_id: "line-uuid-1", production_line_code: "A", production_line_identity_state: "canonical" },
      documents: { items: [item] }, contextual_document_actions: [action], remediation: { cycles: [buildRemediationCycle(), buildRemediationCycle({ capa_cycle_id: "capa-2", round_no: 2 })], actions: [] } });
    renderApp(["/search?site_id=site-1&gxp_type=GMP&context_gxp=GMP&production_line_id=line-uuid-1&line_code=A&history_id=case-1&document_key=capa_cycle%3Acapa-1%3AREPORT&document_id=&document_parent_scope=capa_cycle&document_parent_id=capa-1"]);
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: "Chọn Tài liệu CAPA một" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Báo cáo khắc phục" })).toHaveAttribute("aria-current", "step");
    expect(screen.getByText("Chi tiết vòng khắc phục 1")).toBeInTheDocument();
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();
  });
  it("drops the workflow tab suggestion when access generation changes", async () => {
    const route = "/search?return_queue=inspection&site_id=site-1&gxp_type=GMP&context_gxp=GMP&production_line_id=line-uuid-1&line_code=A&history_id=case-1&event_tab=Kiểm+tra";
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const item = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...item, case_summary: { ...item.case_summary,
      production_line_id: "line-uuid-1", production_line_code: "A", production_line_identity_state: "canonical" } });
    const { credentialCallback } = await renderOidcSearch(route);
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    expect(await screen.findByRole("button", { name: "Kiểm tra thực tế" })).toHaveAttribute("aria-current", "step");
    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
    await waitFor(() => expect(screen.getByRole("button", { name: "Hồ sơ đăng ký" })).toHaveAttribute("aria-current", "step"));
  });
  it("rejects a Case workspace whose Site differs from the selected canonical facility", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const other = buildCaseWorkspace();
    other.case_summary.site_id = "other-site";
    apiMocks.getCaseWorkspace.mockResolvedValue(other);
    renderApp(["/search?site_id=site-1&gxp_type=GMP&production_line_id=line-uuid-1&history_id=case-1"]);
    expect(await screen.findByText("Workspace đọc lại không khớp hồ sơ đã chọn.")).toBeInTheDocument();
    expect(screen.queryByText("HS-001")).not.toBeInTheDocument();
  });
  it("rejects a workflow Case readback for a different production line", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const other = buildCaseWorkspace();
    apiMocks.getCaseWorkspace.mockResolvedValue({ ...other, case_summary: { ...other.case_summary,
      production_line_id: "wrong-line", production_line_code: "A", production_line_identity_state: "canonical" } });
    renderApp(["/search?return_queue=inspection&site_id=site-1&gxp_type=GMP&context_gxp=GMP&production_line_id=line-uuid-1&line_code=A&history_id=case-1&event_tab=Kiểm+tra"]);
    expect(await screen.findByText("Workspace đọc lại không khớp hồ sơ đã chọn.")).toBeInTheDocument();
    expect(screen.queryByText("HS-001")).not.toBeInTheDocument();
  });
  it("discards eligibility issuance readback that finishes after a tab round trip", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({ items: [], issue_readiness: {
      action_key: "issue_business_eligibility", label: "Cấp GCN đủ điều kiện", available: true, reason_code: null, required_permissions: ["certificate.issue"],
    } });
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [] });
    apiMocks.issueBusinessEligibility.mockResolvedValue({ business_eligibility_certificate_id: "synthetic-ddk" });
    let finish!: (value: unknown) => void;
    apiMocks.getBusinessEligibilityDetail.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp GCN đủ điều kiện" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cấp GCN" }));
    await waitFor(() => expect(apiMocks.getBusinessEligibilityDetail).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("tab", { name: "Thông tin chung" }));
    fireEvent.click(screen.getByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    await act(async () => finish({ business_eligibility_certificate_id: "synthetic-ddk", site_id: "site-1", certificate_number: "STALE-SYNTHETIC", linked_gxp_certificates: [], action_readiness: [] }));
    expect(screen.queryByText("STALE-SYNTHETIC")).not.toBeInTheDocument();
    expect(apiMocks.getBusinessEligibilityDetail).toHaveBeenCalledTimes(1);
  });

  it("retains a pending facility issuance lock when leaving and reopening Search", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({ items: [], issue_readiness: {
      action_key: "issue_business_eligibility", label: "Cấp GCN đủ điều kiện", available: true, reason_code: null, required_permissions: ["certificate.issue"],
    } });
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [] });
    let finish!: (value: { business_eligibility_certificate_id: string }) => void;
    apiMocks.issueBusinessEligibility.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp GCN đủ điều kiện" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cấp GCN" }));
    fireEvent.click(screen.getByRole("link", { name: "Tổng quan" }));
    fireEvent.click(screen.getByRole("link", { name: "Tra cứu" }));
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    expect(await screen.findByRole("button", { name: "Cấp GCN đủ điều kiện" })).toBeDisabled();
    expect(apiMocks.issueBusinessEligibility).toHaveBeenCalledTimes(1);
    await act(async () => finish({ business_eligibility_certificate_id: "synthetic-ddk" }));
  });

  it("does not start stale eligibility issuance readback after a tab round trip", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({ items: [], issue_readiness: {
      action_key: "issue_business_eligibility", label: "Cấp GCN đủ điều kiện", available: true, reason_code: null, required_permissions: ["certificate.issue"],
    } });
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [] });
    let finish!: (value: { business_eligibility_certificate_id: string }) => void;
    apiMocks.issueBusinessEligibility.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp GCN đủ điều kiện" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cấp GCN" }));
    fireEvent.click(screen.getByRole("tab", { name: "Thông tin chung" }));
    fireEvent.click(screen.getByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    await screen.findByRole("button", { name: "Cấp GCN đủ điều kiện" });
    await act(async () => finish({ business_eligibility_certificate_id: "synthetic-ddk" }));
    expect(apiMocks.getBusinessEligibilityDetail).not.toHaveBeenCalled();
    expect(apiMocks.issueBusinessEligibility).toHaveBeenCalledTimes(1);
  });

  it("keeps facility eligibility issuance locked when committed write readback fails", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({ items: [], issue_readiness: {
      action_key: "issue_business_eligibility", label: "Cấp GCN đủ điều kiện", available: true, reason_code: null, required_permissions: ["certificate.issue"],
    } });
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [] });
    apiMocks.issueBusinessEligibility.mockResolvedValue({ business_eligibility_certificate_id: "synthetic-ddk" });
    apiMocks.getBusinessEligibilityDetail.mockRejectedValue(new Error("synthetic readback failure"));
    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận ĐĐK" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp GCN đủ điều kiện" }));
    const dialog = screen.getByRole("dialog", { name: "Cấp GCN đủ điều kiện" });
    fireEvent.change(within(dialog).getByLabelText("Số GCN ĐĐK"), { target: { value: "synthetic draft" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cấp GCN" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Không gửi lại");
    expect(within(dialog).getByLabelText("Số GCN ĐĐK")).toHaveValue("synthetic draft");
    expect(within(dialog).getByRole("button", { name: "Cấp GCN" })).toBeDisabled();
    expect(apiMocks.issueBusinessEligibility).toHaveBeenCalledTimes(1);
  });

  it("retains a pending case issuance lock when leaving and reopening Search", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ certificate_issue_readiness: {
      action_key: "issue_certificate", label: "Cấp chứng nhận GxP", available: true, reason_code: null,
      required_permissions: ["certificate.issue"], certificate_type: "GMP", issuance_basis: "inspection_case",
    } }));
    let finish!: (value: { certificate_id: string }) => void;
    apiMocks.issueGxpCertificate.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GPs" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GxP" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cấp giấy chứng nhận" }));
    fireEvent.click(screen.getByRole("link", { name: "Tổng quan" }));
    fireEvent.click(screen.getByRole("link", { name: "Tra cứu" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GPs" }));
    expect(await screen.findByRole("button", { name: "Cấp chứng nhận GxP" })).toBeDisabled();
    expect(apiMocks.issueGxpCertificate).toHaveBeenCalledTimes(1);
    await act(async () => finish({ certificate_id: "synthetic-certificate" }));
  });

  it("keeps case GxP issuance locked when its committed write cannot be read back", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace({ certificate_issue_readiness: {
        action_key: "issue_certificate", label: "Cấp chứng nhận GxP", available: true,
        reason_code: null, required_permissions: ["certificate.issue"], certificate_type: "GMP", issuance_basis: "inspection_case",
      } }))
      .mockRejectedValueOnce(new Error("synthetic readback failure"));
    apiMocks.issueGxpCertificate.mockResolvedValue({ certificate_id: "cert-new", row_version: 1, latest_flag: false });
    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GPs" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GxP" }));
    const dialog = screen.getByRole("dialog", { name: "Cấp giấy chứng nhận GxP" });
    fireEvent.change(within(dialog).getByLabelText("Số GCN"), { target: { value: "synthetic draft" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cấp giấy chứng nhận" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Không gửi lại");
    expect(within(dialog).getByLabelText("Số GCN")).toHaveValue("synthetic draft");
    expect(within(dialog).getByRole("button", { name: "Cấp giấy chứng nhận" })).toBeDisabled();
    expect(apiMocks.issueGxpCertificate).toHaveBeenCalledTimes(1);
  });

  it.each([
    { owner: "application", step: "Hồ sơ đăng ký", trigger: "Sửa Mã hồ sơ", field: "Mã hồ sơ" },
    { owner: "assessment", step: "Hồ sơ đăng ký", trigger: "Sửa Kết quả thẩm định", field: "Kết quả thẩm định" },
    { owner: "plan", step: "Kiểm tra thực tế", trigger: "Sửa Số/Tham chiếu QĐKT", field: "Số/Tham chiếu QĐKT" },
    { owner: "outcome", step: "Kiểm tra thực tế", trigger: "Sửa Kết quả kiểm tra", field: "Kết quả kiểm tra" },
    { owner: "approval", step: "Kiểm tra thực tế", trigger: null, field: "Tham chiếu trình" },
    { owner: "capa", step: "Báo cáo khắc phục", trigger: "Sửa Ghi chú", field: "Ghi chú khắc phục" },
  ])("preserves $owner draft across same-Case workflow and Facility tab navigation", async ({ owner, step, trigger, field }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ remediation: { cycles: [buildRemediationCycle()], actions: [buildCapaAction("update_capa_cycle:capa-1", true)] } }));
    renderApp(["/search"]);await screen.findByText("HS-001");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: step })); });
    if (trigger) await activateInlineEditor(trigger);
    fireEvent.change(screen.getByLabelText(field, { exact: true }), { target: { value: `Unsaved ${owner}` } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: step === "Kiểm tra thực tế" ? "Hồ sơ đăng ký" : "Kiểm tra thực tế" })); });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: step })); });
    expect(screen.getByLabelText(field, { exact: true })).toHaveValue(`Unsaved ${owner}`);
    await act(async () => { fireEvent.click(screen.getByRole("tab", { name: "Thông tin chung" })); });
    await act(async () => { fireEvent.click(screen.getByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" })); });
    expect(screen.getByLabelText(field, { exact: true })).toHaveValue(`Unsaved ${owner}`);
    for (const mutate of [apiMocks.upsertCaseApplication, apiMocks.upsertCaseAssessment, apiMocks.upsertInspectionPlan, apiMocks.upsertInspectionOutcome, apiMocks.createInspectionApprovalSubmission, apiMocks.updateCapaCycle]) expect(mutate).not.toHaveBeenCalled();
    expect(document.querySelectorAll('.document-workspace')).toHaveLength(1);
  });
  beforeEach(() => {
    contextCommit.observe.mockReset();
    searchResultCommit.observe.mockReset();
    certificateWorkspaceCommit.observe.mockReset();
    resetApiMocks();
    resetOidcMocks();
    window.google = {
      accounts: {
        id: {
          initialize: vi.fn(),
          renderButton: vi.fn(),
          prompt: vi.fn(),
          disableAutoSelect: vi.fn(),
        },
      },
    };
    URL.createObjectURL = vi.fn(() => "blob:document-preview");
    URL.revokeObjectURL = vi.fn();
    window.open = vi.fn();
  });

  it("renders the compact authenticated logo header without public legal chrome", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));

    const { container } = renderApp();

    expect(await screen.findByRole("img", { name: "GXP QLCL" })).toHaveAttribute("src", "/gxp-qlcl-logo.png");
    expect(screen.queryByText("GxP QLCL")).not.toBeInTheDocument();
    expect(screen.queryByText("Tra cứu và điều phối nghiệp vụ")).not.toBeInTheDocument();
    // The logo is also present while the authentication-mode request is pending.
    expect(await screen.findByText("operator.local (inspector)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Đăng xuất" })).toBeInTheDocument();
    expect(screen.getByText("Quản lý GxP")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở sản xuất, kinh doanh dược phẩm")).toBeInTheDocument();
    expect(container.querySelector(".header-brand-group")).not.toBeNull();
    expect(container.querySelector(".header-identity-group")).not.toBeNull();
    expect(container.querySelector(".primary-nav")).not.toBeNull();
    expect(container.querySelector(".topbar > .header-brand-group")).not.toBeNull();
    expect(container.querySelector(".topbar > .primary-nav")).not.toBeNull();
    expect(container.querySelector(".topbar > .header-identity-group")).not.toBeNull();
    await waitFor(() => expect(screen.queryByRole("navigation", { name: "Liên kết pháp lý công khai" })).not.toBeInTheDocument());
  });

  it.each(["A-to-B", "same-credential-refresh"])("revalidates admin navigation for every accepted access owner: %s", async scenario => {
    const privileged = { username: "synthetic-A", email: null, subject: "synthetic-A", role_codes: ["admin"], permissions: ["admin.users"] };
    let resolveNext!: (value: typeof privileged) => void;
    apiMocks.getCurrentIdentity.mockResolvedValueOnce(privileged).mockImplementation(() => new Promise(resolve => { resolveNext = resolve; }));
    const view = await renderOidcSearch("/");
    await act(async () => { view.credentialCallback({ credential: "synthetic-A" }); });
    await screen.findByRole("link", { name: "Quản trị" });
    await act(async () => { view.credentialCallback({ credential: scenario === "A-to-B" ? "synthetic-B" : "synthetic-A" }); });
    expect(apiMocks.getCurrentIdentity).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("link", { name: "Quản trị" })).not.toBeInTheDocument();
    await act(async () => resolveNext({ ...privileged, username: "synthetic-B", permissions: ["case.view"], role_codes: ["reader"] }));
    expect(screen.queryByRole("link", { name: "Quản trị" })).not.toBeInTheDocument();
  });

  it("uses backend identity permissions, not local role state, for admin navigation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.getCurrentIdentity.mockResolvedValue({
      username: "manager.local",
      email: null,
      subject: null,
      role_codes: ["manager"],
      permissions: ["case.view", "certificate.approve"],
    });

    renderApp();

    await waitFor(() => expect(apiMocks.getCurrentIdentity).toHaveBeenCalled());
    expect(screen.queryByRole("link", { name: "Quản trị" })).not.toBeInTheDocument();
  });

  it("advertises backed workflow, document and report navigation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    renderApp();

    await waitFor(() => expect(apiMocks.getCurrentIdentity).toHaveBeenCalled());

    const navigation = screen.getByRole("navigation", { name: "Điều hướng chính" });
    expect(within(navigation).getByRole("link", { name: "Tổng quan" })).toHaveAttribute("href", "/");
    expect(within(navigation).getByRole("link", { name: "Tra cứu" })).toHaveAttribute("href", "/search");
    expect(within(navigation).getByRole("link", { name: "Nghiệp vụ" })).toHaveAttribute("href", "/workflow");
    expect(within(navigation).getByRole("link", { name: "Tài liệu" })).toHaveAttribute("href", "/documents");
    expect(within(navigation).getByRole("link", { name: "Báo cáo" })).toHaveAttribute("href", "/reports");
  });

  it("shows protected system status only after backend confirms the admin permission", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.getCurrentIdentity.mockResolvedValue({
      username: "admin.local",
      email: null,
      subject: null,
      role_codes: ["admin"],
      permissions: ["admin.users", "admin.roles"],
    });

    renderApp(["/admin/system-status"]);

    expect(await screen.findByRole("link", { name: "Quản trị" })).toHaveAttribute("href", "/admin/system-status");
    expect(await screen.findByRole("heading", { name: "Trạng thái hệ thống" })).toBeInTheDocument();
    expect(apiMocks.getAdminSystemStatus).toHaveBeenCalled();
  });

  it("renders the privacy page publicly without login and keeps legal navigation available", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("google_oidc", "client-id.apps.googleusercontent.com"));

    const { container } = renderApp(["/privacy"]);

    expect(await screen.findByRole("heading", { name: "GXP QLCL Privacy Policy" })).toBeInTheDocument();
    expect(screen.getByText("Chính sách bảo mật GXP QLCL")).toBeInTheDocument();
    expect(screen.getAllByText("30 August 2026 / 30/08/2026").length).toBeGreaterThan(0);
    const legalFooterNav = screen.getByRole("navigation", { name: "Legal page navigation" });
    expect(within(legalFooterNav).getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
    expect(within(legalFooterNav).getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
    expect(within(legalFooterNav).getByRole("link", { name: "Terms of Service" })).toHaveAttribute("href", "/terms");
    expect(container.querySelector(".legal-page-scroll")).not.toBeNull();
    expect(apiMocks.getDashboardSummary).not.toHaveBeenCalled();
    expect(apiMocks.searchFacilities).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(document.title).toContain("GXP QLCL Privacy Policy");
    });
  });

  it("renders the terms page publicly without login and sets the legal title", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("google_oidc", "client-id.apps.googleusercontent.com"));

    renderApp(["/terms"]);

    expect(await screen.findByRole("heading", { name: "GXP QLCL Terms of Service" })).toBeInTheDocument();
    expect(screen.getByText("Điều khoản sử dụng GXP QLCL")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Legal page navigation" })).toBeInTheDocument();
    expect(apiMocks.getDashboardSummary).not.toHaveBeenCalled();
    expect(apiMocks.searchFacilities).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(document.title).toContain("GXP QLCL Terms of Service");
    });
  });

  it("still renders privacy publicly when getAppStatus rejects", async () => {
    apiMocks.getAppStatus.mockRejectedValue(new Error("status unavailable"));

    renderApp(["/privacy"]);

    expect(await screen.findByRole("heading", { name: "GXP QLCL Privacy Policy" })).toBeInTheDocument();
    expect(screen.getByText("Chính sách bảo mật GXP QLCL")).toBeInTheDocument();
    expect(screen.queryByText("status unavailable")).not.toBeInTheDocument();
  });

  it("still renders terms publicly when getAppStatus rejects", async () => {
    apiMocks.getAppStatus.mockRejectedValue(new Error("status unavailable"));

    renderApp(["/terms"]);

    expect(await screen.findByRole("heading", { name: "GXP QLCL Terms of Service" })).toBeInTheDocument();
    expect(screen.getByText("Điều khoản sử dụng GXP QLCL")).toBeInTheDocument();
    expect(screen.queryByText("status unavailable")).not.toBeInTheDocument();
  });

  it("restores the previous document title when leaving a legal page", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));

    renderApp(["/privacy"]);

    const legalFooterNav = await screen.findByRole("navigation", { name: "Legal page navigation" });
    await waitFor(() => {
      expect(document.title).toContain("GXP QLCL Privacy Policy");
    });

    fireEvent.click(within(legalFooterNav).getByRole("link", { name: "Home" }));

    expect(await screen.findByText("Bảng điều phối nghiệp vụ")).toBeInTheDocument();
    await waitFor(() => {
      expect(document.title).toBe("GxP Web Operator Shell");
    });
  });

  it("prompts sign-in instead of loading search data in google_oidc mode without session", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("google_oidc", null));

    renderApp(["/search"]);

    expect(await screen.findByText("Cần đăng nhập")).toBeInTheDocument();
    expect(apiMocks.searchFacilities).not.toHaveBeenCalled();
  });

  it("keeps only master column filters and removes the redundant facility context summary", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:line-p2", production_line_id: "line-uuid-2", production_line_code: "A", line_code: "A" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [{ id: "case-2", source_type: "case", title: "Case two", occurred_on: "2026-01-02", state: "planned" }] }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    const { container } = renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    expect(screen.getByRole("textbox", { name: "Tên cơ sở" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Phạm vi" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Tìm nhanh" })).not.toBeInTheDocument();
    expect(container.querySelector(".legacy-search-filters")).toBeNull();
    expect(container.querySelector(".facility-context-bar")).toBeNull();
    expect(screen.queryByLabelText("Trạng thái hồ sơ")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tỉnh/thành")).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Chứng nhận" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Xử lý" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Cơ sở/dây chuyền" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Xóa lọc" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Đã tải \d+ \/ \d+/)).not.toBeInTheDocument();
    const tableHead = container.querySelector(".facility-table thead") as HTMLElement;
    expect(container.querySelector(".search-page-header")).toBeNull();
    expect(screen.getByRole("navigation", { name: "Điều hướng chính" })).toBeInTheDocument();
    const gxpRail = container.querySelector(".facility-gxp-rail") as HTMLElement;
    expect(within(gxpRail).getAllByRole("tab").map((item) => item.textContent)).toEqual(["GMP", "GLP", "GMPbb"]);
    expect(within(gxpRail).queryByRole("tab", { name: "Tất cả" })).not.toBeInTheDocument();
    expect(within(gxpRail).getByRole("tab", { name: "GMP" })).toHaveAttribute("aria-selected", "true");
    expect(within(tableHead).getByRole("textbox", { name: "Tên cơ sở" })).toBeInTheDocument();
    expect(within(tableHead).getByRole("textbox", { name: "Phạm vi" })).toBeInTheDocument();
    expect(within(tableHead).queryByRole("combobox", { name: "Trạng thái hồ sơ" })).not.toBeInTheDocument();
    expect(within(tableHead).getByRole("columnheader", { name: "Trạng thái gần nhất" })).toBeInTheDocument();
    expect(tableHead.querySelectorAll("tr")).toHaveLength(1);
    expect(await screen.findByRole("button", { name: "Công ty mới" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Hồ sơ kiểm tra" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dây chuyền mới" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "D.chuyền mới" })).not.toBeInTheDocument();
    for (const label of ["Công ty mới", "Cơ sở mới", "Dây chuyền mới", "Tái đánh giá", "Thay đổi"]) {
      expect(screen.getByRole("button", { name: label })).toBeDisabled();
    }
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toHaveAttribute(
        "title",
        "Chưa có create contract owner-safe để tạo hồ sơ tái đánh giá mới cho ngữ cảnh GMP.",
      );
    });
    expect(screen.queryByText(/^Prev$/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Next$/)).not.toBeInTheDocument();
    expect(container.querySelector(".search-toolbar")).toBeNull();
    expect(container.querySelector(".search-master-history > .history-panel")).not.toBeNull();
    expect(container.querySelector(".facility-workspace-panel .history-panel")).toBeNull();
    expect(container.querySelectorAll(".history-table")).toHaveLength(1);
    expect(container.querySelector(".event-workspace > .panel-header")).toBeNull();
    expect(container.querySelectorAll(".facility-context-facts .status-badge")).toHaveLength(0);
    expect(container.querySelector(".facility-context-code")).toBeNull();
  }, 10000);

  it("keeps filter focus and the master region when an async result replacement fails", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 })
      .mockRejectedValueOnce(new Error("Không tải được kết quả thay thế."));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search"]);

    await screen.findByText("1.1A");
    const nameFilter = screen.getByRole("textbox", { name: "Tên cơ sở" });
    act(() => nameFilter.focus());
    fireEvent.change(nameFilter, { target: { value: "không có" } });

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tải được kết quả thay thế.");
    expect(nameFilter).toHaveFocus();
    expect(screen.getByRole("region", { name: "Danh sách cơ sở" })).toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
  });

  it("keeps the inspection and certificate scopes as one permanent sibling context for every case step", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        evaluation_scope: {
          id: "scope-1",
          row_version: 1,
          source_classification: "STRUCTURED_VALID",
          rendered_prose: null,
          summary_text: "Phạm vi đánh giá canonical của đợt kiểm tra A",
          summary_source: "canonical_projection",
          limitation_text: null,
          editable: false,
          read_only_reason: null,
          taxonomy_version_id: "taxonomy-1",
          gxp_type: "GMP",
          blocks: [],
          taxonomy_nodes: [],
        },
      }),
    );

    const { container } = renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Phạm vi đánh giá" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Phạm vi đánh giá canonical của đợt kiểm tra A")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Phạm vi chứng nhận GPs", hidden: true })).toBeInTheDocument();
    expect(screen.getByText("Thuốc không vô trùng")).toBeInTheDocument();
    expect(container.querySelector(".event-scope-context .scope-information-grid")).not.toBeNull();
    expect(container.querySelector(".inspection-workspace .scope-information-grid")).toBeNull();
    expect(container.querySelector(".event-workspace-body.has-scope-context > .event-step-content + .event-scope-context")).not.toBeNull();
    expect(container.querySelectorAll(".workflow-stepper")).toHaveLength(1);

    const workflowSteps = within(container.querySelector(".workflow-stepper") as HTMLElement);
    for (const step of ["Hồ sơ", "Kiểm tra", "Khắc phục", "Xử lý", "Chứng nhận GxP", "Chứng nhận ĐĐK"]) {
      fireEvent.click(workflowSteps.getByRole("button", { name: CASE_EVENT_LABELS[step] ?? step }));
      expect(workflowSteps.getByRole("button", { name: CASE_EVENT_LABELS[step] ?? step })).toHaveClass("active");
      expect(screen.getAllByRole("tab", { name: "Phạm vi đánh giá" })).toHaveLength(1);
      expect(screen.getAllByRole("heading", { name: "Phạm vi chứng nhận GPs", hidden: true })).toHaveLength(1);
    }

    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(container.querySelector(".inspection-workspace .inspection-detail-grid")).not.toBeNull();
    await flushSearchUrlSync();
  });

  it("keeps unavailable evaluation and certificate scopes empty instead of copying either value", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        evaluation_scope: {
          id: null,
          row_version: null,
          source_classification: null,
          rendered_prose: null,
          summary_text: null,
          summary_source: null,
          limitation_text: null,
          editable: false,
          read_only_reason: "Chưa có phạm vi đánh giá canonical cho hồ sơ này.",
          taxonomy_version_id: null,
          gxp_type: "GMP",
          blocks: [],
          taxonomy_nodes: [],
        },
        linked_gxp_certificates: [{ ...buildCaseWorkspace().linked_gxp_certificates[0], scope_summary: null }],
      }),
    );

    renderApp(["/search"]);

    await screen.findByRole("button", { name: "Kiểm tra thực tế" });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));

    expect(await screen.findByText("Chưa có nội dung phạm vi đánh giá để hiển thị.")).toBeInTheDocument();
    expect(screen.getByText("Chưa có phạm vi chứng nhận GPs cho hồ sơ này.")).toBeInTheDocument();
  });

  it("enables only Tái đánh giá when backend readiness says available and keeps other actions disabled", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(
      buildWorkspace({
        action_readiness: buildWorkspace().action_readiness.map((item) =>
          item.action_key === "create_reassessment_case"
            ? {
                ...item,
                readiness_status: "available",
                detail: "Có thể tạo hồ sơ tái đánh giá mới cho đúng ngữ cảnh cơ sở/GxP/dây chuyền đang chọn.",
                required_permissions: ["case.edit"],
              }
            : item,
        ),
      }),
    );
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled();
    });
    expect(screen.getByRole("button", { name: "Công ty mới" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cơ sở mới" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Dây chuyền mới" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Thay đổi" })).toBeDisabled();
  });

  it("opens the reassessment dialog with selected context, closes on cancel, and keeps the action rail button-only", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(
      buildWorkspace({
        action_readiness: buildWorkspace().action_readiness.map((item) =>
          item.action_key === "create_reassessment_case"
              ? {
                  ...item,
                  readiness_status: "available",
                  detail: "Có thể tạo hồ sơ tái đánh giá mới cho đúng ngữ cảnh cơ sở/GxP/dây chuyền đang chọn.",
                  required_permissions: ["case.edit"],
                }
              : item,
        ),
      }),
    );
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    const { container } = renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled();
    });
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));

    const dialog = await screen.findByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    expect(within(dialog).getByText("Công ty cổ phần dược phẩm Trung ương I")).toBeInTheDocument();
    expect(within(dialog).getByText("GMP")).toBeInTheDocument();
    expect(within(dialog).getByText("A")).toBeInTheDocument();
    expect(within(dialog).getByRole("textbox", { name: "Tiêu chuẩn áp dụng" })).toHaveFocus();
    expect(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Hủy" })).toBeInTheDocument();
    expect(container.querySelector(".search-context-actions .create-inspection-case-panel")).toBeNull();

    fireEvent.click(within(dialog).getByRole("button", { name: "Hủy" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Tái đánh giá" })).toHaveFocus();
  });

  it("creates a reassessment case without refetching search and refreshes workspace/history to the new case", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:line-p2", production_line_id: "line-uuid-2", production_line_code: "A", line_code: "A" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace
      .mockResolvedValueOnce(
        buildWorkspace({
          action_readiness: buildWorkspace().action_readiness.map((item) =>
            item.action_key === "create_reassessment_case"
              ? {
                  ...item,
                  readiness_status: "available",
                  detail: "Có thể tạo hồ sơ tái đánh giá mới cho đúng ngữ cảnh cơ sở/GxP/dây chuyền đang chọn.",
                  required_permissions: ["case.edit"],
                }
              : item,
          ),
        }),
      )
      .mockResolvedValueOnce(
        buildWorkspace({
          history: [
            {
                id: "case-new",
                source_type: "case",
                reference_code: null,
                event_type: "Tái",
                gxp_type: "GMP",
                standard: "WHO-GMP",
                occurred_on: null,
              state: "draft",
            },
            ...buildWorkspace().history,
          ],
          action_readiness: buildWorkspace().action_readiness.map((item) =>
            item.action_key === "create_reassessment_case"
              ? {
                  ...item,
                  readiness_status: "conflict",
                  detail: "Đã có một hồ sơ tái đánh giá chưa kết thúc cho đúng cơ sở/GxP/dây chuyền này.",
                  required_permissions: ["case.edit"],
                }
              : item,
          ),
        }),
      );
    apiMocks.createInspectionCase.mockResolvedValue({
      case_id: "case-new",
      site_id: "site-1",
      gxp_type: "GMP",
      line_code: "A",
      inspection_type: "Tái",
      applicable_standard: "WHO-GMP",
      state: "draft",
      row_version: 1,
      legacy_inspection_id: null,
      legacy_inspection_code: null,
      audit_event_id: "audit-1",
    });
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace())
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          case_summary: {
            ...buildCaseWorkspace().case_summary,
            id: "case-new",
            legacy_inspection_id: null,
            legacy_inspection_code: null,
            state: "draft",
          },
          application: {
            ...buildCaseWorkspace().application,
            dossier_code: null,
          },
        }),
      );

    const { container } = renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled();
    });
    const createAction = screen.getByRole("button", { name: "Tái đánh giá" });
    fireEvent.click(createAction);

    const dialog = await screen.findByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Tiêu chuẩn áp dụng" }), { target: { value: "WHO-GMP" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));

    await waitFor(() => {
      expect(apiMocks.createInspectionCase).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.createInspectionCase).toHaveBeenCalledWith(
      "site-1",
      {
        gxp_type: "GMP",
        line_code: "A",
        production_line_id: "line-uuid-2",
        applicable_standard: "WHO-GMP",
        source_case_id: "case-1",
      },
      expect.objectContaining({
        username: "operator.local",
        role: "inspector",
      }),
      true,
      null,
    );
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-uuid-2");
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).not.toBeInTheDocument();
    });
    expect(await screen.findByRole("heading", { name: "Thông tin hồ sơ" })).toBeInTheDocument();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("keeps the reassessment dialog open while submit is pending and allows escape close when idle", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:line-p2", production_line_id: "line-uuid-2", production_line_code: "A", line_code: "A" })], total_count: 1, offset: 0, limit: 100 });
    const reassessmentReadyWorkspace = buildWorkspace({
      action_readiness: buildWorkspace().action_readiness.map((item) =>
        item.action_key === "create_reassessment_case"
          ? {
              ...item,
              readiness_status: "available",
              detail: "Có thể tạo hồ sơ tái đánh giá mới cho đúng ngữ cảnh cơ sở/GxP/dây chuyền đang chọn.",
              required_permissions: ["case.edit"],
            }
          : item,
      ),
    });
    apiMocks.getFacilityWorkspace
      .mockResolvedValueOnce(reassessmentReadyWorkspace)
      .mockResolvedValueOnce(buildWorkspace({
        ...reassessmentReadyWorkspace,
        history: [{
          id: "case-pending", source_type: "case", reference_code: null, event_type: "Tái",
          gxp_type: "GMP", standard: null, occurred_on: null, state: "draft",
        }, ...reassessmentReadyWorkspace.history],
      }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    let releaseCreate: () => void = () => {};
    apiMocks.createInspectionCase.mockImplementation(
      () =>
        new Promise((resolve) => {
          releaseCreate = () =>
            resolve({
              case_id: "case-pending",
              site_id: "site-1",
              gxp_type: "GMP",
              line_code: "A",
              inspection_type: "Tái",
              applicable_standard: null,
              state: "draft",
              row_version: 1,
              legacy_inspection_id: null,
              legacy_inspection_code: null,
              audit_event_id: "audit-pending",
            });
        }),
    );

    renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled();
    });
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    let dialog = await screen.findByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));

    await waitFor(() => {
      expect(within(screen.getByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).getByRole("button", { name: "Đang tạo..." })).toBeDisabled();
    });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).toBeInTheDocument();

     releaseCreate();
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).not.toBeInTheDocument();
    });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled();
    });
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    dialog = await screen.findByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Tái đánh giá" })).toHaveFocus();
  });

  it("shows backend 409 conflict for reassessment create clearly and keeps selected facility intact", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(
      buildWorkspace({
        action_readiness: buildWorkspace().action_readiness.map((item) =>
          item.action_key === "create_reassessment_case"
            ? {
                ...item,
                readiness_status: "available",
                detail: "Có thể tạo hồ sơ tái đánh giá mới cho đúng ngữ cảnh cơ sở/GxP/dây chuyền đang chọn.",
                required_permissions: ["case.edit"],
              }
            : item,
        ),
      }),
    );
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createInspectionCase.mockRejectedValue(Object.assign(new Error("An open inspection case already exists for the selected facility/GxP/line context."), { status: 409 }));

    renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled();
    });
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    const dialog = await screen.findByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "An open inspection case already exists for the selected facility/GxP/line context.",
    );
    expect(screen.getByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).toBeInTheDocument();
    expect(screen.getAllByText("1.1A").length).toBeGreaterThan(0);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it.each(["accepted_without_canonical", "unknown_transport"] as const)(
    "never retries reassessment Case creation after %s and preserves the submitted standard",
    async (failureMode) => {
      apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
      apiMocks.searchFacilities.mockResolvedValue({
        items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100,
      });
      const ready = buildWorkspace({
        action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case"
          ? { ...item, readiness_status: "available", required_permissions: ["case.edit"] } : item),
      });
      // The second GET may succeed but must contain the exact newly-created Case UUID.
      apiMocks.getFacilityWorkspace.mockResolvedValue(ready);
      apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
      if (failureMode === "accepted_without_canonical") {
        apiMocks.createInspectionCase.mockResolvedValue({
          case_id: "case-not-yet-visible", site_id: "site-1", gxp_type: "GMP", line_code: "A",
          inspection_type: "Tái", applicable_standard: "WHO-GMP", state: "draft",
          row_version: 1, legacy_inspection_id: null, legacy_inspection_code: null, audit_event_id: "audit-accepted",
        });
      } else {
        apiMocks.createInspectionCase.mockRejectedValue(new TypeError("transport ended before response"));
      }
      renderApp(["/search"]);
      expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
      await waitFor(() => expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled());
      fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
      const dialog = await screen.findByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
      const standard = within(dialog).getByRole("textbox", { name: "Tiêu chuẩn áp dụng" });
      fireEvent.change(standard, { target: { value: "WHO-GMP" } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
      expect(await within(dialog).findByRole("alert")).toHaveTextContent("Không gửi lại");
      expect(within(dialog).getByRole("status")).toHaveTextContent("Giữ nguyên tiêu chuẩn đã gửi");
      expect(standard).toHaveAttribute("readonly");
      expect(standard).toHaveValue("WHO-GMP");
      expect(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" })).toBeDisabled();
      expect(within(dialog).getByRole("button", { name: "Hủy" })).toBeDisabled();
      fireEvent.keyDown(window, { key: "Escape" });
      expect(dialog).toBeInTheDocument();
      fireEvent.change(standard, { target: { value: "Mismatched repeated request" } });
      fireEvent.submit(dialog.querySelector("form")!);
      expect(standard).toHaveValue("WHO-GMP");
      expect(apiMocks.createInspectionCase).toHaveBeenCalledOnce();
      fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
      expect(dialog).toBeInTheDocument();
    },
  );

  it("uses the canonical GMPbb value in the vertical result rail", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({
      items: [
        buildSearchResult({
          result_key: "site-gmpbb:GMPbb:",
          gxp_type: "GMPbb",
          context_code: "88.1",
          facility_name: "Nhà máy GMPbb",
          certificate_scope_summary: "Bao bì vô trùng",
        }),
      ],
      total_count: 1,
      offset: 0,
      limit: 100,
    });
    apiMocks.getFacilityWorkspace.mockResolvedValue(
      buildWorkspace({
        summary: {
          ...buildWorkspace().summary,
          selected_gxp_type: "GMPbb",
        },
      }),
    );
    apiMocks.getCaseWorkspace.mockResolvedValue(null);

    renderApp(["/search?gxp_type=GMPbb"]);

    expect(await screen.findByRole("cell", { name: "Nhà máy GMPbb" })).toBeInTheDocument();
    expect(apiMocks.searchFacilities.mock.calls[0][0].gxp_type).toBe("GMPbb");
    expect(screen.getByRole("tab", { name: "GMPbb" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("columnheader", { name: "GxP" })).not.toBeInTheDocument();
  });

  it("keeps the default GMP result rail while hiding the redundant GxP column", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);

    renderApp(["/search"]);

    expect(await screen.findByRole("tab", { name: "GMP" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("columnheader", { name: "GxP" })).not.toBeInTheDocument();
  });

  it("formats result and history dates as dd-mm-yyyy and keeps selected rows highlighted in the workspace", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(
      buildWorkspace({
        history: [
          {
            ...buildWorkspace().history[0],
            state: "inspection_completed",
          },
          { ...buildWorkspace().history[1], event_type: "Tái + Mới" },
        ],
      }),
    );
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    const { container } = renderApp(["/search"]);

    expect(await screen.findByText("01-08-2026")).toBeInTheDocument();
    await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    const historyTable = container.querySelector(".history-table");
    expect(screen.getByText("05-08-2026")).toBeInTheDocument();
    expect(within(historyTable as HTMLElement).getByRole("columnheader", { name: "Loại" })).toBeInTheDocument();
    expect(within(historyTable as HTMLElement).getByText("Tái + Mới")).toBeInTheDocument();
    expect(within(historyTable as HTMLElement).getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Loại",
      "Tiêu chuẩn",
      "Ngày",
    ]);
    expect(historyTable?.querySelector("tbody tr")).toHaveAttribute("title", "Đã hoàn tất kiểm tra");
    expect(historyTable?.querySelector("tbody tr")?.querySelectorAll("td")).toHaveLength(3);
    await waitFor(() => {
      expect(
        within(historyTable as HTMLElement)
          .getAllByRole("row")
          .some((row) => row.getAttribute("aria-selected") === "true"),
      ).toBe(true);
    });
    expect(
      within(historyTable as HTMLElement)
        .getAllByRole("row")
        .find((row) => row.getAttribute("aria-selected") === "true"),
    ).toHaveClass("selected");
    fireEvent.click(screen.getByRole("tab", { name: "Thông tin chung" }));
    expect(await screen.findByText("01-06-2026")).toBeInTheDocument();
    expect(screen.getByText("31-12-2026")).toBeInTheDocument();
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
  });

  it("renders the evidenced general information layout with canonical values and no inferred certificate limits", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(
      buildWorkspace({
        summary: {
          ...buildWorkspace().summary,
          company_legal_address: "456 Trụ sở công ty",
          current_certificate_number: "GCN-789",
          current_certificate_issue_date: "2026-03-15",
          current_certificate_expiry: "2027-03-15",
          current_certificate_standard: "PIC/S-GMP",
          current_certificate_status: "active",
          certificate_scope_summary: "Dây chuyền thuốc nước",
        },
      }),
    );
    apiMocks.getCaseWorkspace.mockResolvedValue(null);

    renderApp(["/search?facility_tab=Thông%20tin%20chung"]);

    expect(await screen.findByRole("heading", { name: "Thông tin về cơ sở và công ty" })).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Thông tin về GxP" })).toBeInTheDocument();
    expect(screen.getByText("Công ty A")).toBeInTheDocument();
    expect(screen.getByText("456 Trụ sở công ty")).toBeInTheDocument();
    expect(screen.getByText("Rajesh Kamat, Tổng Giám đốc")).toBeInTheDocument();
    expect(screen.getByText("Nhật Bản")).toBeInTheDocument();
    expect(screen.getByText("Hà Hoàng Phương")).toBeInTheDocument();
    expect(screen.getAllByText("Nhà máy A").length).toBeGreaterThan(0);
    expect(screen.getAllByText("KCN A").length).toBeGreaterThan(0);
    expect(screen.getByText("QA: 0903 000 000")).toBeInTheDocument();
    expect(screen.getByText("Dược sĩ A")).toBeInTheDocument();
    expect(screen.getByText("QA Lead B")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở dừng hoạt động từ 31/12/2020")).toBeInTheDocument();
    expect(screen.getByText("GCN-789")).toBeInTheDocument();
    expect(screen.getByText("15-03-2026")).toBeInTheDocument();
    expect(screen.getByText("15-03-2027")).toBeInTheDocument();
    expect(screen.getByText("PIC/S-GMP")).toBeInTheDocument();
    expect(screen.getByText("Dây chuyền thuốc nước")).toBeInTheDocument();
    expect(screen.getByText("Chưa có dữ liệu giới hạn.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Thông tin về GxP" })).toContainElement(screen.getByText("GCN-789"));
    expect(screen.getByRole("region", { name: "Thông tin về cơ sở và công ty" })).toContainElement(screen.getByText("456 Trụ sở công ty"));
    expect(apiMocks.getGxpCertificateDetail).not.toHaveBeenCalled();
    expect(screen.getByText("Còn hiệu lực", { selector: ".status-badge" })).toBeInTheDocument();
  });

  it("keeps facility-name abbreviations presentation-only inside the result grid", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({
      items: [
        buildSearchResult({
          facility_name: "Công ty cổ phần dược phẩm và trang thiết bị y tế",
        }),
      ],
      total_count: 1,
      offset: 0,
      limit: 100,
    });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);

    renderApp(["/search"]);

    expect(await screen.findByText("Cty CP DP và TTBYT")).toBeInTheDocument();
  });

  it("appends additional server pages without Prev/Next controls and keeps selection stable", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({
        items: [
          buildSearchResult({ result_key: "site-1:GMP:canonical:line-p1", context_code: "1.1A", production_line_id: "line-p1", production_line_code: "A", line_code: "A" }),
          buildSearchResult({ result_key: "site-1:GMP:canonical:line-p2", context_code: "1.1B", production_line_id: "line-p2", production_line_code: "A", line_code: "A" }),
        ],
        total_count: 3,
        offset: 0,
        limit: 100,
      })
      .mockResolvedValueOnce({
        items: [buildSearchResult({ result_key: "site-1:GMP:C", context_code: "1.1C", line_code: "C" })],
        total_count: 3,
        offset: 2,
        limit: 100,
      });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);

    renderApp(["/search"]);

    expect((await screen.findAllByText("1.1A")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Đã tải 2 / 3")).not.toBeInTheDocument();
    const scrollRegion = screen.getByTestId("facility-table-scroll");
    Object.defineProperty(scrollRegion, "scrollTop", { configurable: true, value: 260 });
    Object.defineProperty(scrollRegion, "clientHeight", { configurable: true, value: 200 });
    Object.defineProperty(scrollRegion, "scrollHeight", { configurable: true, value: 400 });

    fireEvent.scroll(scrollRegion);

    await waitFor(() => {
      expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText("1.1C")).toBeInTheDocument();
    expect(screen.queryByText("3 dòng")).not.toBeInTheDocument();
    expect(screen.queryByText(/^Prev$/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Next$/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("1.1B"));

    await waitFor(() => {
      const lastCall = apiMocks.getFacilityWorkspace.mock.calls.at(-1);
      expect(lastCall?.[0]).toBe("site-1");
       expect(lastCall?.[3]).toBe("GMP");
       expect(lastCall?.[4]).toBe("A");
       expect(lastCall?.[6]).toBe("line-p2");
    });
    fireEvent.click(screen.getByRole("tab", { name: "Giấy chứng nhận GPs" }));
    await waitFor(() => {
      const lastCall = apiMocks.listSiteGxpCertificates.mock.calls.at(-1);
      expect(lastCall?.[6]).toBe("line-p2");
    });
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
  });

  it("does not synthesize ProductionLine UUIDs for legacy-unlinked or facility-wide UI selections", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({
      items: [
        buildSearchResult({ result_key: "site-1:GMP:legacy:A", context_code: "legacy-A", production_line_id: null, production_line_code: "A", production_line_identity_state: "legacy_unlinked", line_code: "A" }),
        buildSearchResult({ result_key: "site-1:GMP:facility", context_code: "facility", production_line_id: null, production_line_code: null, production_line_identity_state: "facility_wide", line_code: null }),
      ], total_count: 2, offset: 0, limit: 100,
    });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);
    renderApp(["/search"]);
    expect(await screen.findByText("legacy-A")).toBeInTheDocument();
    fireEvent.click(screen.getByText("legacy-A"));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull());
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận GPs" }));
    await waitFor(() => expect(apiMocks.listSiteGxpCertificates.mock.calls.at(-1)?.[6]).toBeNull());
    fireEvent.click(screen.getByText("facility"));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull());
    fireEvent.click(await screen.findByRole("tab", { name: "Giấy chứng nhận GPs" }));
    await waitFor(() => expect(apiMocks.listSiteGxpCertificates.mock.calls.at(-1)?.[6]).toBeNull());
  });

  it("renders history beside master results and keeps event workflow inside its facility tab", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    const { container } = renderApp(["/search"]);

    const workspacePanel = await screen.findByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" });
    expect(workspacePanel).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("navigation", { name: "Quy trình xử lý sự kiện" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Thông tin hồ sơ" })).toBeInTheDocument();
    expect(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi")).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Hồ sơ đăng ký" })).not.toBeInTheDocument();
    expect(container.querySelector(".workspace-context-strip")).toBeNull();
    expect(container.querySelector(".search-master-history > .legacy-master-pane > .results-panel")).not.toBeNull();
    expect(container.querySelector(".search-master-history > .history-panel")).not.toBeNull();
    expect(container.querySelector(".facility-workspace-panel .history-panel")).toBeNull();
    expect(container.querySelectorAll(".history-table")).toHaveLength(1);
    expect(container.querySelector(".event-workspace-detail-pane.detail-pane .event-workspace")).not.toBeNull();
  });

  it("keeps one history pane available across facility tabs and opens event detail on explicit selection", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    const { container } = renderApp(["/search?event_tab=Ki%E1%BB%83m+tra"]);
    await screen.findByRole("heading", { name: "Kế hoạch kiểm tra" });
    const history = container.querySelector(".history-table");
    for (const tab of ["Thông tin chung", "Giấy chứng nhận GxP", "Giấy chứng nhận đủ điều kiện"]) {
      fireEvent.click(screen.getByRole("tab", { name: FACILITY_TAB_LABELS[tab as FacilityTab] }));
      expect(container.querySelector(".history-table")).toBe(history);
      expect(container.querySelectorAll(".history-table")).toHaveLength(1);
      expect(history?.querySelector("tr.selected")).toHaveAttribute("aria-selected", "true");
      expect(container.querySelector(".facility-table tr.selected")).not.toBeNull();
    }
    fireEvent.click(within(history as HTMLElement).getByText("Thay đổi"));
    await screen.findByText("Điều chỉnh địa chỉ kho bảo quản");
    expect(screen.getByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" })).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(1);
  });

  it("manually activates facility tabs while focus navigation preserves exact context and makes no requests", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    const { container } = render(<MemoryRouter initialEntries={["/search?gxp_type=GMP&result_key=site-1%3AGMP%3AA&production_line_id=line-uuid-1&history_id=case-1&event_tab=Kiểm+tra"]}>
      <SearchRouteNavigator to="/search" /><App />
    </MemoryRouter>);
    await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    await act(async () => { await apiMocks.getCaseWorkspace.mock.results[0].value; });
    await screen.findByRole("heading", { name: "Kế hoạch kiểm tra" });
    const tablist = screen.getByRole("tablist", { name: "Tab nghiệp vụ cơ sở" });
    const tabs = within(tablist).getAllByRole("tab");
    const master = container.querySelector(".facility-table");
    const history = container.querySelector(".history-table");
    act(() => tabs[1].focus());
    for (const key of ["ArrowRight", "End", "Home"]) fireEvent.keyDown(document.activeElement!, { key });
    expect(tabs[0]).toHaveFocus();
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.listSiteGxpCertificates).not.toHaveBeenCalled();
    expect(apiMocks.listSiteBusinessEligibilityCertificates).not.toHaveBeenCalled();
    fireEvent.keyDown(tabs[0], { key: "Enter" });
    expect(screen.getByRole("tabpanel", { name: "Thông tin chung" })).toBeInTheDocument();
    fireEvent.keyDown(tabs[0], { key: "ArrowLeft" });
    expect(tabs[3]).toHaveFocus();
    fireEvent.keyDown(tabs[3], { key: " " });
    await waitFor(() => expect(apiMocks.listSiteBusinessEligibilityCertificates).toHaveBeenCalledTimes(1));
    expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
    expect(tabs.filter((tab) => tab.tabIndex === 0)).toEqual([tabs[3]]);
    fireEvent.click(tabs[1]);
    await screen.findByRole("heading", { name: "Kế hoạch kiểm tra" });
    // Keys on a real nested workflow control must not reach the facility owner.
    fireEvent.keyDown(screen.getByRole("button", { name: "Kiểm tra thực tế" }), { key: "ArrowRight" });
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("route-location")).toHaveTextContent("history_id=case-1");
    expect(screen.getByTestId("route-location")).toHaveTextContent("production_line_id=line-uuid-1");
    expect(container.querySelector(".facility-table")).toBe(master);
    expect(container.querySelector(".history-table")).toBe(history);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    fireEvent.click(tabs[0]);
    const changeRow = within(history as HTMLElement).getByText("Thay đổi").closest("tr")!;
    act(() => changeRow.focus());
    fireEvent.keyDown(changeRow, { key: "Enter" });
    await screen.findByText("Điều chỉnh địa chỉ kho bảo quản");
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(tabs[1]).toHaveAttribute("tabindex", "0");
    expect(changeRow).toHaveFocus();
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(1);
  });

  it("updates history for the exact new physical line while retaining master rows and hiding stale history during loading", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), buildSearchResult({ result_key: "site-1:GMP:canonical:line-2", context_code: "1.1A-2", production_line_id: "line-2" })], total_count: 2, offset: 0, limit: 100 });
    const nextWorkspace = buildWorkspace({ summary: { ...buildWorkspace().summary, context_code: "1.1A-2", selected_production_line_id: "line-2" }, history: [{ ...buildWorkspace().history[0], id: "case-line-2", standard: "Tiêu chuẩn dây chuyền thứ hai" }] });
    let resolveWorkspace!: (value: ReturnType<typeof buildWorkspace>) => void;
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(buildWorkspace()).mockImplementationOnce(() => new Promise((resolve) => { resolveWorkspace = resolve; }));
    apiMocks.getCaseWorkspace.mockImplementation((id: string) => Promise.resolve(buildCaseWorkspace({ case_summary: { ...buildCaseWorkspace().case_summary, id } })));
    const { container } = renderApp(["/search"]);
    const initialHistory = await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    fireEvent.click(within(initialHistory).getByText("Định kỳ"));
    await screen.findByRole("heading", { name: "Thông tin hồ sơ" });
    const master = container.querySelector(".facility-table");
    fireEvent.click(within(master as HTMLElement).getByText("1.1A-2"));
    expect(await screen.findByText("Đang tải lịch sử của ngữ cảnh đang chọn...")).toBeInTheDocument();
    expect(container.querySelector(".history-table")).toBeNull();
    expect(container.querySelector(".facility-table")).toBe(master);
    expect(within(master as HTMLElement).getByText("1.1A-2")).toBeInTheDocument();
    expect(screen.queryByText("Đang tải danh sách cơ sở...")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeDisabled();
    await act(async () => { resolveWorkspace(nextWorkspace); });
    const nextEvent = await screen.findByText("Tiêu chuẩn dây chuyền thứ hai");
    fireEvent.click(nextEvent);
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenLastCalledWith("case-line-2", expect.anything(), true, null));
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-2");
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe("A");
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(within(container.querySelector(".history-table") as HTMLElement).queryByText("Đổi địa chỉ")).not.toBeInTheDocument();
  });

  it.each([
    { name: "canonical same-code UUID", production_line_id: "line-2", line_code: "A", production_line_identity_state: "canonical", result_grain: "production_line" },
    { name: "legacy-unlinked", production_line_id: null, line_code: "A", production_line_identity_state: "legacy_unlinked", result_grain: "production_line" },
    { name: "facility-wide", production_line_id: null, line_code: null, production_line_identity_state: "facility_wide", result_grain: "facility" },
  ])("hides every old business surface at the first commit when selecting $name", async (identity) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    const target = buildSearchResult({ ...identity, result_key: `target-${identity.name}`, context_code: "target-B" });
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), target], total_count: 2, offset: 0, limit: 100 });
    const previous = buildWorkspace();
    previous.action_readiness[3] = { ...previous.action_readiness[3], readiness_status: "available" };
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(previous).mockImplementationOnce(() => new Promise(() => {}));
    const { container } = renderApp(["/search?facility_tab=Thông+tin+chung"]);
    await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    const snapshots: { history: boolean; detail: boolean; action: boolean }[] = [];
    contextCommit.observe.mockImplementation((key: string) => {
      if (key === target.result_key) snapshots.push({
        history: Boolean(container.querySelector(".history-table")),
        detail: Boolean(container.querySelector(".facility-context-bar")),
        action: !(screen.getByRole("button", { name: "Tái đánh giá" }) as HTMLButtonElement).disabled,
      });
    });
    const row = within(container.querySelector(".facility-table") as HTMLElement).getByText("target-B").closest("tr")!;
    fireEvent.keyDown(row, { key: "Enter" });
    expect(snapshots.length).toBeGreaterThan(0);
    expect(snapshots[0]).toEqual({ history: false, detail: false, action: false });
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe(identity.production_line_id);
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe(identity.line_code);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    await flushSearchUrlSync();
  });

  it("hides a same-facility workspace in the first render owned by a new access generation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("google_oidc", "client-id.apps.googleusercontent.com"));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(buildWorkspace()).mockImplementationOnce(() => new Promise(() => {}));
    oidcMocks.isOidcSessionValid.mockReturnValue(true);
    oidcMocks.decodeOidcCredential.mockImplementation((credential: string) => ({
      token: credential,
      email: `${credential}@example.test`,
      name: credential,
      subject: credential,
      expires_at_epoch_seconds: 4_102_444_800,
    }));
    renderApp(["/search"]);
    await waitFor(() => expect(window.google?.accounts?.id?.initialize).toHaveBeenCalledOnce());
    const credentialCallback = (
      vi.mocked(window.google!.accounts!.id!.initialize).mock.calls[0][0].callback
    ) as (response: { credential?: string }) => void;
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    const snapshots: boolean[] = [];
    contextCommit.observe.mockImplementation(() => {
      snapshots.push(Boolean(document.querySelector(".history-table")));
    });

    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });

    expect(snapshots.length).toBeGreaterThan(0);
    expect(snapshots[0]).toBe(false);
    expect(screen.queryByRole("table", { name: "Lịch sử kiểm tra & thay đổi" })).not.toBeInTheDocument();
    expect(await screen.findByText("Đang tải lịch sử của ngữ cảnh đang chọn...")).toBeInTheDocument();
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
  });

  it("does not project A-owned search rows in the first render of credential B", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("google_oidc", "client-id.apps.googleusercontent.com"));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    oidcMocks.isOidcSessionValid.mockReturnValue(true);
    oidcMocks.decodeOidcCredential.mockImplementation((credential: string) => ({
      token: credential,
      email: `${credential}@example.test`,
      name: credential,
      subject: credential,
      expires_at_epoch_seconds: 4_102_444_800,
    }));
    renderApp(["/search"]);
    await waitFor(() => expect(window.google?.accounts?.id?.initialize).toHaveBeenCalledOnce());
    const credentialCallback = (
      vi.mocked(window.google!.accounts!.id!.initialize).mock.calls[0][0].callback
    ) as (response: { credential?: string }) => void;
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({
      resultKeys: ["site-1:GMP:A"],
    })));
    const snapshots: Array<{ resultKeys: string[]; selectedResultKey: string | null }> = [];
    searchResultCommit.observe.mockImplementation((snapshot) => { snapshots.push(snapshot); });

    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });

    expect(snapshots.length).toBeGreaterThan(0);
    expect(snapshots[0]).toMatchObject({ resultKeys: [], selectedResultKey: null });
  });

  it("removes search rows and selection in the first logout render", async () => {
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const { credentialCallback } = await renderOidcSearch();
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({
      resultKeys: ["site-1:GMP:A"],
    })));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Đăng xuất" })); });

    expect(screen.queryByTestId("facility-table-scroll")).not.toBeInTheDocument();
    expect(await screen.findByText("Cần đăng nhập")).toBeInTheDocument();
  });

  it.each(["success", "error"] as const)(
    "rejects a late credential-A search %s after credential B is ready",
    async (lateOutcome) => {
      const requestA = deferredSearchPage();
      const requestB = deferredSearchPage();
      apiMocks.searchFacilities.mockImplementationOnce(() => requestA.promise).mockImplementationOnce(() => requestB.promise);
      apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
      const { credentialCallback } = await renderOidcSearch();
      await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
      await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1));
      await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
      await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
      const rowB = buildSearchResult({ result_key: "site-B:GMP:B", site_id: "site-B", context_code: "B", production_line_id: "line-B" });
      await act(async () => requestB.resolve({ items: [rowB], total_count: 1, offset: 0, limit: 100 }));
      await waitFor(() => expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({
        resultKeys: ["site-B:GMP:B"],
      })));

      await act(async () => {
        if (lateOutcome === "success") {
          requestA.resolve({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
        } else {
          requestA.reject(new Error("credential A stale failure"));
        }
      });

      expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({
        resultKeys: ["site-B:GMP:B"],
        selectedResultKey: "site-B:GMP:B",
      }));
      expect(screen.queryByText("credential A stale failure")).not.toBeInTheDocument();
    },
  );

  it("owns reversed A to B to A search responses by access generation and request operation", async () => {
    const firstA = deferredSearchPage();
    const requestB = deferredSearchPage();
    const currentA = deferredSearchPage();
    apiMocks.searchFacilities.mockImplementationOnce(() => firstA.promise)
      .mockImplementationOnce(() => requestB.promise)
      .mockImplementationOnce(() => currentA.promise);
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const { credentialCallback } = await renderOidcSearch();
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1));
    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(3));
    const currentRow = buildSearchResult({ result_key: "site-A:GMP:current", site_id: "site-A", context_code: "A-current", production_line_id: "line-current" });
    await act(async () => currentA.resolve({ items: [currentRow], total_count: 1, offset: 0, limit: 100 }));
    await waitFor(() => expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({
      resultKeys: ["site-A:GMP:current"],
    })));

    await act(async () => {
      requestB.resolve({ items: [buildSearchResult({ result_key: "site-B:GMP:stale" })], total_count: 1, offset: 0, limit: 100 });
      firstA.resolve({ items: [buildSearchResult({ result_key: "site-A:GMP:stale" })], total_count: 1, offset: 0, limit: 100 });
    });

    expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({
      resultKeys: ["site-A:GMP:current"],
      selectedResultKey: "site-A:GMP:current",
    }));
  });

  it("restarts pagination at offset zero for a new access owner and retains it on same-session rerenders", async () => {
    const pageA = Array.from({ length: 100 }, (_, index) => buildSearchResult({
      result_key: `site-A:GMP:${index}`,
      context_code: `A-${index}`,
      production_line_id: `line-A-${index}`,
    }));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: pageA, total_count: 101, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: [buildSearchResult({ result_key: "site-A:GMP:100", context_code: "A-100" })], total_count: 101, offset: 100, limit: 100 })
      .mockResolvedValueOnce({ items: [buildSearchResult({ result_key: "site-B:GMP:0", site_id: "site-B", context_code: "B-0" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const { credentialCallback } = await renderOidcSearch();
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await screen.findByText("A-0");
    const scrollRegion = screen.getByTestId("facility-table-scroll");
    Object.defineProperty(scrollRegion, "scrollTop", { configurable: true, value: 260 });
    Object.defineProperty(scrollRegion, "clientHeight", { configurable: true, value: 200 });
    Object.defineProperty(scrollRegion, "scrollHeight", { configurable: true, value: 400 });
    fireEvent.scroll(scrollRegion);
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    expect(apiMocks.searchFacilities.mock.calls[1][0].offset).toBe(100);

    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(3));
    expect(apiMocks.searchFacilities.mock.calls[2][0].offset).toBe(0);
    await screen.findByText("B-0");
    await act(async () => { fireEvent.click(screen.getByText("B-0")); });
    await flushSearchUrlSync();
    await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    expect(screen.getByText("B-0")).toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(3);
  });

  it("does not resolve an explicit deep link from the previous access owner's rows", async () => {
    const requestB = deferredSearchPage();
    const target = buildSearchResult({ result_key: "site-1:GMP:target", context_code: "target", production_line_id: "line-target" });
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: [target], total_count: 1, offset: 0, limit: 100 })
      .mockImplementationOnce(() => requestB.promise);
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const { credentialCallback } = await renderOidcSearch("/search?result_key=site-1%3AGMP%3Atarget&site_id=site-1&production_line_id=line-target&context_gxp=GMP");
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1));

    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });

    expect(searchResultCommit.observe).toHaveBeenLastCalledWith(expect.objectContaining({ resultKeys: [], selectedResultKey: null }));
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    await act(async () => requestB.resolve({ items: [target], total_count: 1, offset: 0, limit: 100 }));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
  });

  it("does not carry an old workspace error into the first committed render of B", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), buildSearchResult({ result_key: "B", context_code: "target-B", production_line_id: "line-2" })], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockRejectedValueOnce(new Error("Error owned by A")).mockImplementationOnce(() => new Promise(() => {}));
    const { container } = renderApp(["/search"]);
    await screen.findByText("Error owned by A");
    const snapshots: boolean[] = [];
    contextCommit.observe.mockImplementation((key: string) => { if (key === "B") snapshots.push(Boolean(screen.queryByText("Error owned by A"))); });
    fireEvent.click(within(container.querySelector(".facility-table") as HTMLElement).getByText("target-B"));
    expect(snapshots[0]).toBe(false);
    await flushSearchUrlSync();
  });

  it("keeps B when the cancelled request A completes after B", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), buildSearchResult({ result_key: "B", context_code: "target-B", production_line_id: "line-2" })], total_count: 2, offset: 0, limit: 100 });
    let finishA!: (value: ReturnType<typeof buildWorkspace>) => void;
    let finishB!: (value: ReturnType<typeof buildWorkspace>) => void;
    apiMocks.getFacilityWorkspace.mockImplementationOnce(() => new Promise((resolve) => { finishA = resolve; })).mockImplementationOnce(() => new Promise((resolve) => { finishB = resolve; }));
    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1));
    const master = container.querySelector(".facility-table");
    fireEvent.click(within(master as HTMLElement).getByText("target-B"));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    await act(async () => { finishB(buildWorkspace({ history: [{ ...buildWorkspace().history[0], id: "case-B", standard: "History B" }] })); });
    await screen.findByText("History B");
    await act(async () => { finishA(buildWorkspace()); });
    expect(screen.getByText("History B")).toBeInTheDocument();
    expect(screen.queryByText("Đổi địa chỉ")).not.toBeInTheDocument();
    expect(container.querySelector(".facility-table")).toBe(master);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
  });

  it("does not publish a confirmed mutation's late refresh over the newly selected line", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), buildSearchResult({ result_key: "B", context_code: "target-B", production_line_id: "line-2" })], total_count: 2, offset: 0, limit: 100 });
    const previous = buildWorkspace();
    previous.action_readiness[3] = { ...previous.action_readiness[3], readiness_status: "available" };
    let finishRefresh!: (value: ReturnType<typeof buildWorkspace>) => void;
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(previous).mockImplementationOnce(() => new Promise((resolve) => { finishRefresh = resolve; })).mockResolvedValueOnce(buildWorkspace({ history: [] }));
    apiMocks.createInspectionCase.mockResolvedValue({ case_id: "confirmed-case-A" });
    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    fireEvent.click(within(container.querySelector(".facility-table") as HTMLElement).getByText("target-B"));
    await screen.findByText(/Chưa có lịch sử kiểm tra hoặc thay đổi/);
    await act(async () => { finishRefresh(buildWorkspace({ history: [{ ...previous.history[0], id: "confirmed-case-A", standard: "Confirmed A" }] })); });
    expect(screen.queryByText("Confirmed A")).not.toBeInTheDocument();
    expect(screen.getByText(/Chưa có lịch sử kiểm tra hoặc thay đổi/)).toBeInTheDocument();
    expect(apiMocks.createInspectionCase).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(3);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it.each(["GMP", "GLP", "GMPbb"])("opens the %s certificate UUID from a report link, not the first certificate", async (gxp) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    const resultKey = `site-1:${gxp}:A`;
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: resultKey, gxp_type: gxp, gxp_types: [gxp] })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const cert = { certificate_id: "cert-A", site_id: "site-1", case_id: "case-1", certificate_type: gxp, line_code: "A", context_match_kind: "exact_line", latest_flag: true, certificate_number: "SAME-NUMBER", issue_date: null, expiry_date: null, applicable_standard: "WHO-GMP", issuing_authority: null, status: "active" };
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [cert, { ...cert, certificate_id: "cert-B" }] });
    apiMocks.getGxpCertificateDetail.mockImplementation(async (id: string) => ({ ...cert, certificate_id: id, facility_name: "Nhà máy A", scope_summary: `Scope ${id}`, action_readiness: [] }));
    const params = new URLSearchParams({ site_id: "site-1", result_key: resultKey, gxp_type: gxp, production_line_id: "line-uuid-1", facility_tab: "Giấy chứng nhận GxP", certificate_id: "cert-B" });
    renderApp([`/search?${params}`]);
    expect(await screen.findByText("Scope cert-B")).toBeInTheDocument();
    expect(apiMocks.getGxpCertificateDetail).not.toHaveBeenCalledWith("cert-A", expect.anything(), expect.anything(), expect.anything());
  });

  it.each(["missing", ""])("does not substitute another certificate when the requested UUID is missing or empty (%s)", async (targetId) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const cert = { certificate_id: "cert-A", site_id: "site-1", case_id: "case-1", certificate_type: "GMP", line_code: "A", context_match_kind: "exact_line", latest_flag: true, certificate_number: "GCN-A", issue_date: null, expiry_date: null, applicable_standard: "WHO-GMP", issuing_authority: null, status: "active" };
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [cert] });
    const params = new URLSearchParams({ site_id: "site-1", result_key: "site-1:GMP:A", gxp_type: "GMP", production_line_id: "line-uuid-1", facility_tab: "Giấy chứng nhận GxP", certificate_id: targetId });
    renderApp([`/search?${params}`]);
    expect(await screen.findByText("Không tìm thấy giấy chứng nhận trong ngữ cảnh đã chọn.")).toBeInTheDocument();
    expect(apiMocks.getGxpCertificateDetail).not.toHaveBeenCalled();
  });

  it.each(["site", "case", "certificate"] as const)("rejects report certificate detail with wrong %s identity", async (mismatch) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const cert = { certificate_id: "cert-A", site_id: "site-1", case_id: "case-1", certificate_type: "GMP", line_code: "A", context_match_kind: "exact_line", latest_flag: true, certificate_number: "GCN-A", issue_date: null, expiry_date: null, applicable_standard: "WHO-GMP", issuing_authority: null, status: "active" };
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [cert] });
    apiMocks.getGxpCertificateDetail.mockResolvedValue({ ...cert, certificate_id: mismatch === "certificate" ? "other" : cert.certificate_id,
      site_id: mismatch === "site" ? "other" : cert.site_id, case_id: mismatch === "case" ? "other" : cert.case_id,
      facility_name: "Nhà máy A", scope_summary: "STALE DETAIL", action_readiness: [] });
    const params = new URLSearchParams({ site_id: "site-1", result_key: "site-1:GMP:A", gxp_type: "GMP", production_line_id: "line-uuid-1", facility_tab: "Giấy chứng nhận GxP", certificate_id: "cert-A" });
    renderApp([`/search?${params}`]);
    expect(await screen.findByText("Chi tiết giấy chứng nhận không khớp định danh hoặc ngữ cảnh.")).toBeInTheDocument();
    expect(screen.queryByText("STALE DETAIL")).not.toBeInTheDocument();
  });

  it("hides certificate data at the first B commit and throughout B loading and error", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), buildSearchResult({ result_key: "B", context_code: "target-B", production_line_id: "line-2" })], total_count: 2, offset: 0, limit: 100 });
    let failB!: (error: Error) => void;
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(buildWorkspace()).mockImplementationOnce(() => new Promise((_resolve, reject) => { failB = reject; }));
    const certificate = { certificate_id: "cert-A", site_id: "site-1", case_id: "case-1", certificate_type: "GMP", line_code: "A", context_match_kind: "exact_line", latest_flag: true, certificate_number: "CERTIFICATE-A", issue_date: null, expiry_date: null, applicable_standard: "WHO-GMP", issuing_authority: null, status: "active" };
    apiMocks.listSiteGxpCertificates.mockResolvedValueOnce({ items: [certificate] }).mockResolvedValueOnce({ items: [] });
    apiMocks.getGxpCertificateDetail.mockResolvedValue({ ...certificate, facility_name: "Nhà máy A", scope_summary: "Certificate details A", action_readiness: [] });
    const { container } = renderApp(["/search?facility_tab=Giấy+chứng+nhận+GxP"]);
    await screen.findByText("Certificate details A");
    const snapshots: boolean[] = [];
    contextCommit.observe.mockImplementation((key: string) => { if (key === "B") snapshots.push(Boolean(screen.queryByText("Certificate details A") || screen.queryByText("CERTIFICATE-A"))); });
    fireEvent.click(within(container.querySelector(".facility-table") as HTMLElement).getByText("target-B"));
    expect(snapshots[0]).toBe(false);
    expect(screen.queryByText("Certificate details A")).not.toBeInTheDocument();
    await act(async () => { failB(new Error("Workspace B unavailable")); });
    await screen.findByText("Workspace B unavailable");
    expect(screen.queryByText("CERTIFICATE-A")).not.toBeInTheDocument();
    expect(container.querySelector(".history-table")).toBeNull();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
  });

  it.each([
    { parameter: "&facility_tab=wrong-tab", selected: "Các đợt kiểm tra & thay đổi" },
    { parameter: "&facility_tab=", selected: "Các đợt kiểm tra & thay đổi" },
    { parameter: "", selected: "Các đợt kiểm tra & thay đổi" },
    { parameter: "&facility_tab=Thông+tin+chung", selected: "Thông tin chung" },
  ])("normalizes initial facility tab input $parameter without losing tab semantics", async ({ parameter, selected }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    render(<MemoryRouter initialEntries={[`/search?gxp_type=GMP${parameter}`]}><SearchRouteNavigator to="/search" /><App /></MemoryRouter>);
    await screen.findByRole("tabpanel", { name: FACILITY_TAB_LABELS[selected as FacilityTab] });
    const tabs = within(screen.getByRole("tablist", { name: "Tab nghiệp vụ cơ sở" })).getAllByRole("tab");
    expect(tabs.filter((tab) => tab.getAttribute("aria-selected") === "true")).toHaveLength(1);
    expect(tabs.filter((tab) => tab.tabIndex === 0)).toHaveLength(1);
    await waitFor(() => expect(new URLSearchParams(screen.getByTestId("route-location").textContent ?? "").get("facility_tab")).toBe(selected === "Thông tin chung" ? selected : null));
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
  });

  it.each(["&facility_tab=wrong-tab", "&facility_tab=", "", "&facility_tab=Giấy+chứng+nhận+GxP"])("handles external tab input %s through Back and Forward without normalization loops", async (parameter) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    render(<MemoryRouter initialEntries={["/search?gxp_type=GMP&facility_tab=Thông+tin+chung"]}>
      <SearchRouteNavigator to={`/search?gxp_type=GMP${parameter}`} /><App />
    </MemoryRouter>);
    await screen.findByRole("tabpanel", { name: "Thông tin chung" });
    await waitFor(() => expect(screen.getByTestId("route-location")).toHaveTextContent("result_key="));
    const selected = parameter.includes("GxP") ? "Giấy chứng nhận GxP" : "Các đợt kiểm tra & thay đổi";
    for (const [button, tab] of [["Đi tới ngữ cảnh khác", selected], ["Quay lại ngữ cảnh trước", "Thông tin chung"], ["Tới ngữ cảnh tiếp theo", selected]]) {
      fireEvent.click(screen.getByRole("button", { name: button }));
      await screen.findByRole("tabpanel", { name: FACILITY_TAB_LABELS[tab as FacilityTab] });
      expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
      expect(screen.getByRole("tab", { name: FACILITY_TAB_LABELS[tab as FacilityTab] })).toHaveAttribute("tabindex", "0");
      await waitFor(() => expect(new URLSearchParams(screen.getByTestId("route-location").textContent ?? "").get("facility_tab")).toBe(tab === "Các đợt kiểm tra & thay đổi" ? null : tab));
    }
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(4);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(4);
  });

  it("external navigation wins over an initial A normalization in the same layout commit", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockImplementation((query: { gxp_type: string }) => Promise.resolve({ items: [buildSearchResult(query.gxp_type === "GLP" ? { result_key: "B", gxp_type: "GLP", production_line_id: "line-2" } : {})], total_count: 1, offset: 0, limit: 100 }));
    apiMocks.getFacilityWorkspace.mockImplementation((_site, _auth, _stub, _gxp, _line, _token, uuid) => Promise.resolve(buildWorkspace(uuid === "line-2" ? { history: [{ ...buildWorkspace().history[0], id: "case-B" }] } : {})));
    const destination = "/search?gxp_type=GLP&result_key=B&production_line_id=line-2&history_id=missing-B";
    render(<MemoryRouter initialEntries={["/search?gxp_type=GMP"]}>
      <SearchRouteNavigator to={destination} />
      <NavigateOnInitialHistoryCommit to={destination} />
      <App />
    </MemoryRouter>);
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-2"));
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("route-location")).toHaveTextContent("gxp_type=GLP");
    expect(screen.getByTestId("route-location")).toHaveTextContent("history_id=missing-B");
    await screen.findByText(/Không tìm thấy hồ sơ được liên kết/);
    expect(apiMocks.getCaseWorkspace.mock.calls.some((call) => call[0] === "case-B" || call[0] === "missing-B")).toBe(false);
  });

  it.each(["case-B", "stale-explicit-history"])("keeps exact external B identity and explicit history %s during navigation", async (historyId) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    const first = buildSearchResult();
    const second = buildSearchResult({ result_key: "B", context_code: "target-B", gxp_type: "GLP", production_line_id: "line-2" });
    apiMocks.searchFacilities.mockImplementation((query: { gxp_type: string }) => Promise.resolve({ items: [query.gxp_type === "GLP" ? second : first], total_count: 1, offset: 0, limit: 100 }));
    let finishB!: (value: ReturnType<typeof buildWorkspace>) => void;
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(buildWorkspace()).mockImplementationOnce(() => new Promise((resolve) => { finishB = resolve; }));
    const { container } = render(<MemoryRouter initialEntries={["/search?gxp_type=GMP"]}>
      <SearchRouteNavigator to={`/search?gxp_type=GLP&result_key=B&production_line_id=line-2&history_id=${historyId}&facility_tab=Thông+tin+chung&event_tab=Kiểm+tra`} />
      <App />
    </MemoryRouter>);
    await screen.findByRole("table", { name: "Lịch sử kiểm tra & thay đổi" });
    // This user-click test starts from a settled route; the preceding test
    // deliberately exercises navigation before initial normalization settles.
    await waitFor(() => expect(screen.getByTestId("route-location")).toHaveTextContent("history_id=case-1"));
    const snapshots: boolean[] = [];
    contextCommit.observe.mockImplementation((key: string) => { if (key === "B") snapshots.push(Boolean(container.querySelector(".history-table") || container.querySelector(".facility-context-bar"))); });
    fireEvent.click(screen.getByRole("button", { name: "Đi tới ngữ cảnh khác" }));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(snapshots[0]).toBe(false);
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-2");
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[3]).toBe("GLP");
    const history = { ...buildWorkspace().history[0], id: "case-B", standard: "Only B history" };
    await act(async () => { finishB(buildWorkspace({ history: [history] })); });
    if (historyId === "case-B") {
      await screen.findByText("Only B history");
      expect(container.querySelector(".history-table tr.selected")).not.toBeNull();
      expect(screen.getByRole("tab", { name: "Thông tin chung" })).toHaveAttribute("aria-selected", "true");
    } else {
      await screen.findByText(/Không tìm thấy hồ sơ được liên kết/);
      expect(container.querySelector(".history-table")).toBeNull();
      expect(apiMocks.getCaseWorkspace.mock.calls.some((call) => call[0] === "case-B")).toBe(false);
      expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeDisabled();
    }
    expect(screen.getByTestId("route-location")).toHaveTextContent(`history_id=${historyId}`);
    expect(screen.getByTestId("route-location")).toHaveTextContent("production_line_id=line-2");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
  });

  it("shows workspace errors in the history pane once and retains selectable master results", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockRejectedValue(new Error("Không thể tải lịch sử cơ sở"));
    const { container } = renderApp(["/search"]);
    expect(await screen.findByRole("alert")).toHaveTextContent("Không thể tải lịch sử cơ sở");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(container.querySelector(".search-master-history .history-table")).toBeNull();
    expect(container.querySelector(".facility-table tr.selected")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeDisabled();
    expect(apiMocks.getCaseWorkspace).not.toHaveBeenCalled();
  });

  it("replaces the previous context error with loading and recovers history when selecting another facility", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult(), buildSearchResult({ result_key: "site-2:GMP:canonical:line-2", site_id: "site-2", context_code: "2.1A", production_line_id: "line-2" })], total_count: 2, offset: 0, limit: 100 });
    let resolveWorkspace!: (value: ReturnType<typeof buildWorkspace>) => void;
    apiMocks.getFacilityWorkspace.mockRejectedValueOnce(new Error("Lỗi cơ sở trước")).mockImplementationOnce(() => new Promise((resolve) => { resolveWorkspace = resolve; }));
    const { container } = renderApp(["/search"]);
    await screen.findByRole("alert");
    fireEvent.click(within(container.querySelector(".facility-table") as HTMLElement).getByText("2.1A"));
    expect(await screen.findByText("Đang tải lịch sử của ngữ cảnh đang chọn...")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Đang tải workspace" })).toBeInTheDocument();
    await act(async () => { resolveWorkspace(buildWorkspace({ history: [] })); });
    expect(await screen.findByText(/Chưa có lịch sử kiểm tra hoặc thay đổi/)).toBeInTheDocument();
    expect(screen.queryByText("Lỗi cơ sở trước")).not.toBeInTheDocument();
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[0]).toBe("site-2");
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-2");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("renders genuine empty history beside master without requesting event detail", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const { container } = renderApp(["/search"]);
    expect(await screen.findByText(/Chưa có lịch sử kiểm tra hoặc thay đổi/)).toBeInTheDocument();
    expect(container.querySelector(".search-master-history .history-table")).not.toBeNull();
    expect(container.querySelector(".facility-table tr.selected")).not.toBeNull();
    expect(apiMocks.getCaseWorkspace).not.toHaveBeenCalled();
    expect(apiMocks.getChangeRequestWorkspace).not.toHaveBeenCalled();
  });

  it("selects history by keyboard without refetching master results or losing facility context across tabs", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    const { container } = renderApp(["/search"]);
    await screen.findByRole("heading", { name: "Thông tin hồ sơ" });
    const historyRows = within(container.querySelector(".history-table") as HTMLElement).getAllByRole("row").slice(1);
    const facilityRow = container.querySelector(".facility-table tbody tr.selected");
    act(() => historyRows[0].focus());
    fireEvent.keyDown(historyRows[0], { key: "ArrowDown" });
    expect(historyRows[1]).toHaveFocus();
    expect(historyRows[0]).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.getChangeRequestWorkspace).not.toHaveBeenCalled();
    fireEvent.keyDown(historyRows[1], { key: "Enter" });
    await screen.findByText("Điều chỉnh địa chỉ kho bảo quản");
    expect(historyRows[1]).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Thông tin chung" }));
    fireEvent.click(screen.getByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" }));
    expect(container.querySelector(".history-table tbody tr.selected")).toHaveAttribute("aria-label", historyRows[1].getAttribute("aria-label"));
    expect(container.querySelector(".facility-table tbody tr.selected")).toBe(facilityRow);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(1);
  });

  it("updates only the right event pane when history selection changes and keeps ActionCard free of duplicated facility context", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());

    const { container } = renderApp(["/search"]);

    expect(await screen.findByRole("button", { name: "Công ty mới" })).toBeInTheDocument();
    const actionPanel = container.querySelector(".action-panel");
    expect(actionPanel).not.toBeNull();
    expect(actionPanel?.textContent ?? "").not.toContain("1.1A");
    expect(actionPanel?.textContent ?? "").not.toContain("Nhà máy A");
    expect(actionPanel?.textContent ?? "").not.toContain("Công ty cổ phần dược phẩm Trung ương I");

    await waitFor(() => {
      expect(container.querySelector(".history-table")).not.toBeNull();
    });
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));

    await waitFor(() => expect(screen.getByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument());
    expect(screen.queryByRole("heading", { name: "TD-01" })).not.toBeInTheDocument();
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Đề nghị" })).toBeInTheDocument();
    expect(within(container.querySelector(".event-workspace") as HTMLElement).getByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("switches between case and change-request workspaces without stale detail or master-search refetch", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace())
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          application: {
            ...buildCaseWorkspace().application,
            dossier_code: "HS-001-RETURN",
          },
        }),
      );
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(
      buildChangeRequestWorkspace({
        legacy_change_request_id: 189,
        scope_label: null,
        requester_name: null,
        handled_on: null,
        handled_by_name: null,
        result_label: null,
        approval_reference: null,
        details: [
          {
            change_detail_id: "change-detail-189",
            legacy_change_detail_id: 157,
            classification_id: null,
            classification_label: "Điều chỉnh cách ghi địa chỉ",
            approval_status: null,
            old_value: "No cu",
            new_value: "No moi",
            note: null,
          },
        ],
      }),
    );

    const { container } = renderApp(["/search"]);

    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("heading", { name: "KT-2026-GMP-A" })).not.toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);

    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));

    expect(screen.queryByRole("heading", { name: "TD-01" })).not.toBeInTheDocument();
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Thông tin hồ sơ" })).not.toBeInTheDocument();
    expect(screen.queryByText("Không tải được workspace thay đổi")).not.toBeInTheDocument();

    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Định kỳ"));

    expect(await screen.findByText("HS-001-RETURN")).toBeInTheDocument();
    expect(screen.queryByText("Điều chỉnh địa chỉ kho bảo quản")).not.toBeInTheDocument();
    expect(screen.queryByText("Không tải được workspace hồ sơ")).not.toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(1);
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("surfaces the backend change-request error message instead of a generic hidden failure", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockRejectedValue(new Error("404 Change request not found."));

    const { container } = renderApp(["/search"]);

    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("heading", { name: "KT-2026-GMP-A" })).not.toBeInTheDocument();
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));

    expect(await screen.findByText("Không tải được workspace thay đổi")).toBeInTheDocument();
    expect(screen.getByText("404 Change request not found.")).toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("renders case-linked workflow steps without refetching master search or changing selected rows", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        remediation: {
          cycles: [buildRemediationCycle({ submitted_on: "2026-08-09", assessed_on: "2026-08-12", assessor_name: "Chuyên viên B", result: "Đạt", status: "accepted", notes: "Đã hoàn tất" })],
        },
      }),
    );

    const { container } = renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Kiểm tra/ }));
    expect((await screen.findAllByText("QĐ-KT-01")).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /Báo cáo khắc phục/ }));
    expect(await screen.findByText("Lịch sử khắc phục")).toBeInTheDocument();
    expect(screen.getByText("Đạt")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Xử lý/ }));
    expect(screen.queryByText("Đề xuất cấp chứng nhận")).not.toBeInTheDocument();
    expect(screen.getByText("Tiếp nhận hồ sơ")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tài liệu" })).not.toBeInTheDocument();
    expect(screen.getByText("Tài liệu liên quan")).toBeInTheDocument();
    expect(await screen.findByText("Quyết định cấp CC")).toBeInTheDocument();
    expect(screen.getByText("8 qd cap cc GMP.docx")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mở Quyết định cấp CC" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Lịch sử Quyết định cấp CC" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Tạo Quyết định cấp CC" })).not.toBeInTheDocument();
    expect(screen.getByText("Thiếu contract input nghiệp vụ typed theo ngữ cảnh; không hiển thị thao tác tạo generic.")).toBeInTheDocument();

    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getChangeRequestWorkspace).not.toHaveBeenCalled();
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  }, 10000);

  it("renders contextual documents from backend workflow_step without local family mapping", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        contextual_document_actions: [
          {
            checklist_key: "case:case-1:CUSTOM_OWNER_DOC",
            label: "Tài liệu owner test",
            family_code: "CUSTOM_OWNER_DOC",
            workflow_step: "Xử lý",
            parent_scope: "case",
            parent_id: "case-1",
            status: "available",
            document_id: "doc-owner-test",
            document_type_code: "CUSTOM_OWNER_DOC",
            title: "Owner test",
            original_filename: "owner-test.docx",
            issued_on: "2026-08-09T00:00:00Z",
            available_variant_types: ["editable_docx"],
            detail_available: true,
            actions: [
              { action_key: "open", label: "Mở", available: true, disabled_reason: null, required_permissions: ["document.read"] },
              { action_key: "create", label: "Tạo", available: false, disabled_reason: "not-ready", required_permissions: ["document.write"] },
              { action_key: "history", label: "Lịch sử", available: true, disabled_reason: null, required_permissions: ["document.read"] },
            ],
          },
        ],
      }),
    );

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    expect(screen.queryByText("Tài liệu owner test")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Xử lý/ }));
    expect(await screen.findByText("Tài liệu owner test")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Kiểm tra/ }));
    expect(screen.queryByText("Tài liệu owner test")).not.toBeInTheDocument();
    await flushSearchUrlSync();
  });

  it("shows document action errors locally and keeps the selected workspace context", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.openCaseDocumentCurrentContent.mockRejectedValue(buildApiError("403 User is missing required permission.", 403));

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Xử lý/ }));
    fireEvent.click(screen.getByRole("button", { name: "Mở Quyết định cấp CC" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("403 User is missing required permission.");
    expect(screen.getByRole("button", { name: /Xử lý/ })).toHaveAttribute("aria-current", "step");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();
  });

  it.each(["ready", "error"])("keeps document selection and an unsaved processing draft through an authoritative same-context refresh: %s", async (state) => {
    const base = buildCaseWorkspace();
    const document = { ...base.contextual_document_actions[1], workflow_step: "Hồ sơ", family_code: "INSPECTION_KE_HOACH_KT", actions: [
      ...base.contextual_document_actions[1].actions.filter(action => action.action_key !== "create"),
      { action_key: "create", label: "Tạo", available: true, disabled_reason: null, required_permissions: [], family_code: "INSPECTION_KE_HOACH_KT", parent_scope: "case", parent_id: "case-1", create_gxp_type: "GMP", create_storage_scope: "inspection_folder", create_output_filename: "khkt.docx", create_endpoint: "/cases/case-1/documents/inspection-ke-hoach-kt/render", create_http_method: "POST", create_input_readiness: "CANONICAL_INPUT_READY", create_input_blocked_reason: null },
    ] };
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    let release!: (value: ReturnType<typeof buildWorkspace>) => void;
    let rejectRefresh!: (error: Error) => void;
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace()).mockResolvedValueOnce(buildWorkspace()).mockImplementationOnce(() => new Promise((resolve, reject) => { release = resolve; rejectRefresh = reject; }));
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(buildCaseWorkspace({ contextual_document_actions: [document] })).mockResolvedValue(buildCaseWorkspace({ processing: { ...base.processing, row_version: 9 }, contextual_document_actions: [document] }));
    apiMocks.getDocumentDetail.mockResolvedValue({ document_id: document.document_id, family_code: document.family_code, case_id: "case-1", title: "Exact selected document", variants: [], generation_runs: [] });
    apiMocks.renderCaseInspectionPlan.mockResolvedValue({});
    renderApp(["/search"]);
    await screen.findByText("HS-001"); fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    fireEvent.click(screen.getByRole("button", { name: "Chọn Quyết định cấp CC" })); await screen.findByText("Exact selected document");
    await activateInlineEditor("Sửa Kết quả thẩm định");
    fireEvent.change(screen.getByLabelText("Kết quả thẩm định"), { target: { value: "unsaved processing draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Tạo Quyết định cấp CC" }));
    await screen.findByText("Đang tải workspace");
    expect(screen.queryByRole("table", { name: "Danh sách tài liệu liên quan" })).not.toBeInTheDocument();
    if (state === "error") {
      await act(async () => rejectRefresh(new Error("refresh failed")));
      expect(screen.getByRole("heading", { name: "Chưa tải được workspace" })).toBeInTheDocument();
      expect(screen.queryByRole("table", { name: "Danh sách tài liệu liên quan" })).not.toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Tải lại workspace" }));
      await screen.findByRole("table", { name: "Danh sách tài liệu liên quan" });
    } else await act(async () => release(buildWorkspace()));
    expect(screen.getByLabelText("Kết quả thẩm định")).toHaveValue("unsaved processing draft");
    expect(screen.getByRole("button", { name: "Chọn Quyết định cấp CC" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Exact selected document")).toBeInTheDocument();
    expect(apiMocks.getDocumentDetail).toHaveBeenCalledTimes(1);
    expect(apiMocks.renderCaseInspectionPlan).toHaveBeenCalledWith(
      "/cases/case-1/documents/inspection-ke-hoach-kt/render",
      {},
      expect.any(Object),
      true,
      null,
    );
    expect(apiMocks.renderCaseInspectionPlan).toHaveBeenCalledTimes(1);
    expect(apiMocks.renderTemplateDocx).not.toHaveBeenCalled();
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(state === "error" ? 3 : 2);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    apiMocks.upsertCaseAssessment.mockRejectedValue(buildApiError("stale", 409));
    fireEvent.click(screen.getByRole("button", { name: "Lưu Kết quả thẩm định" }));
    await screen.findByRole("alert");
    expect(apiMocks.upsertCaseAssessment.mock.calls[0][1]).toMatchObject({ expected_version: 2, assessment_result: "unsaved processing draft" });
    expect(screen.getByLabelText("Kết quả thẩm định")).toHaveValue("unsaved processing draft");
    expect(apiMocks.upsertCaseAssessment).toHaveBeenCalledTimes(1);
  });

  it("uses only the advertised typed Case target for KHKT and does not retry a 409", async () => {
    const base = buildCaseWorkspace();
    const document = {
      ...base.contextual_document_actions[0],
      checklist_key: "case:case-1:INSPECTION_KE_HOACH_KT",
      label: "Kế hoạch kiểm tra",
      family_code: "INSPECTION_KE_HOACH_KT",
      workflow_step: "Kiểm tra",
      actions: [
        { action_key: "open", label: "Mở", available: false, disabled_reason: "Chưa có tệp hiện hành để mở.", required_permissions: ["document.read"] },
        {
          action_key: "create", label: "Tạo", available: true, disabled_reason: null, required_permissions: ["document.write"],
          family_code: "INSPECTION_KE_HOACH_KT", parent_scope: "case", parent_id: "case-1",
          create_endpoint: "/cases/case-1/documents/inspection-ke-hoach-kt/render", create_http_method: "POST",
          create_input_readiness: "CANONICAL_INPUT_READY", create_input_blocked_reason: null,
        },
        { action_key: "history", label: "Lịch sử", available: false, disabled_reason: "Chưa có lịch sử tài liệu để xem.", required_permissions: ["document.read"] },
      ],
    };
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [document] }));
    apiMocks.renderCaseInspectionPlan.mockRejectedValue(buildApiError("Kế hoạch đã được tạo bởi phiên khác.", 409));

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    const create = screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" });
    await waitFor(() => expect(create).toBeEnabled());
    fireEvent.click(create);

    expect(await screen.findByRole("alert")).toHaveTextContent("Tài liệu đã thay đổi");
    expect(screen.getByRole("alert")).toHaveTextContent("Kế hoạch đã được tạo bởi phiên khác.");
    expect(apiMocks.renderCaseInspectionPlan).toHaveBeenCalledTimes(1);
    expect(apiMocks.renderTemplateDocx).not.toHaveBeenCalled();
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
  });

  it("keeps KHKT create disabled until the matching runtime readiness GET is ready", async () => {
    const base = buildCaseWorkspace();
    const document = {
      ...base.contextual_document_actions[0],
      checklist_key: "case:case-1:INSPECTION_KE_HOACH_KT",
      label: "Kế hoạch kiểm tra",
      family_code: "INSPECTION_KE_HOACH_KT",
      workflow_step: "Kiểm tra",
      parent_scope: "case" as const,
      parent_id: "case-1",
      document_id: null,
      actions: [{
        action_key: "create" as const,
        label: "Tạo",
        available: true,
        disabled_reason: null,
        required_permissions: ["document.write"],
        family_code: "INSPECTION_KE_HOACH_KT",
        parent_scope: "case" as const,
        parent_id: "case-1",
        create_endpoint: "/cases/case-1/documents/inspection-ke-hoach-kt/render",
        create_http_method: "POST" as const,
        create_input_readiness: "CANONICAL_INPUT_READY" as const,
        create_input_blocked_reason: null,
      }],
    };
    let resolveReadiness!: (value: {
      case_id: string; family_code: "INSPECTION_KE_HOACH_KT"; gxp_type: string;
      canonical_input_status: "ready"; template_binary_status: "ready";
      inspection_folder_status: "ready"; ready_to_attempt_render: boolean; blocked_reasons: string[];
    }) => void;
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [document] }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness.mockImplementation(() => new Promise(resolve => { resolveReadiness = resolve; }));

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    const create = await screen.findByRole("button", { name: "Tạo Kế hoạch kiểm tra" });
    expect(create).toBeDisabled();
    expect(screen.getByText("Đang kiểm tra khả năng tạo tài liệu...")).toBeInTheDocument();
    fireEvent.click(create);
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledTimes(1);

    await act(async () => resolveReadiness({
      case_id: "case-1",
      family_code: "INSPECTION_KE_HOACH_KT",
      gxp_type: "GMP",
      canonical_input_status: "ready",
      template_binary_status: "ready",
      inspection_folder_status: "ready",
      ready_to_attempt_render: true,
      blocked_reasons: [],
    }));
    expect(create).toBeEnabled();
  });

  it("keeps KHKT create blocked and explains runtime prerequisites returned by the backend", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [buildKhktDocument()] }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness.mockResolvedValue(buildKhktReadiness("case-1", {
      template_binary_status: "blocked",
      ready_to_attempt_render: false,
      blocked_reasons: ["template_binary_or_contract_unavailable"],
    }));

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(await screen.findByText(/Mẫu Kế hoạch kiểm tra chưa sẵn sàng/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeDisabled();
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
  });

  it.each([401, 403, 404, 409, 422])("fails closed on KHKT readiness GET %s without retry or generic fallback", async status => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [buildKhktDocument()] }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness.mockRejectedValue(buildApiError(`readiness ${status}`, status));

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(`readiness ${status}`);
    expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Thử kiểm tra lại" })).toBeEnabled();
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledTimes(1);
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
    expect(apiMocks.renderTemplateDocx).not.toHaveBeenCalled();
  });

  it("retries only after an explicit readiness retry and then enables the typed create", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [buildKhktDocument()] }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness
      .mockRejectedValueOnce(new Error("network unavailable"))
      .mockResolvedValueOnce(buildKhktReadiness());

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    const retry = await screen.findByRole("button", { name: "Thử kiểm tra lại" });
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledTimes(1);
    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeEnabled());
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledTimes(2);
  });

  it.each([
    { create_endpoint: "/cases/other/documents/inspection-ke-hoach-kt/render" },
    { create_http_method: "GET" },
  ])("rejects mismatched KHKT create metadata before readiness or POST: $create_endpoint $create_http_method", async actionOverrides => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [buildKhktDocument("case-1", actionOverrides)] }));

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("create contract KHKT");
    expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeDisabled();
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).not.toHaveBeenCalled();
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
  });

  it.each([
    { case_id: "other-case" },
    { family_code: "INSPECTION_QD_KT" },
    { gxp_type: "GLP" },
  ])("rejects a KHKT readiness response owned by another identity: $case_id $family_code $gxp_type", async readinessOverrides => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [buildKhktDocument()] }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness.mockResolvedValue(buildKhktReadiness("case-1", readinessOverrides));

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("không khớp hồ sơ");
    expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeDisabled();
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
  });

  it("does not probe KHKT readiness without a selected Case", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [], total_count: 0, offset: 0, limit: 100 });
    renderApp(["/search"]);
    await screen.findByText("Không có kết quả");
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).not.toHaveBeenCalled();
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });

  it("owns KHKT readiness across Case A → B → A and ignores every superseded response", async () => {
    const history = ["A", "B"].map(suffix => ({
      id: `case-${suffix}`,
      source_type: "case",
      reference_code: `KT-${suffix}`,
      event_type: `Case ${suffix}`,
      gxp_type: "GMP",
      standard: "WHO-GMP",
      occurred_on: `2026-08-0${suffix === "A" ? 1 : 2}`,
      state: "inspection_scheduled",
    }));
    let resolveOldA!: (value: ReturnType<typeof buildKhktReadiness>) => void;
    let resolveB!: (value: ReturnType<typeof buildKhktReadiness>) => void;
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseWorkspace.mockImplementation(async (caseId: string) => buildCaseWorkspace({
      case_summary: { ...buildCaseWorkspace().case_summary, id: caseId },
      contextual_document_actions: [buildKhktDocument(caseId)],
    }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness.mockImplementation((caseId: string) => {
      const call = apiMocks.getCaseInspectionPlanRuntimeReadiness.mock.calls.length;
      if (call === 1) return new Promise(resolve => { resolveOldA = resolve; });
      if (caseId === "case-B") return new Promise(resolve => { resolveB = resolve; });
      return Promise.resolve(buildKhktReadiness("case-A"));
    });

    renderApp(["/search"]);
    await waitFor(() => expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledWith("case-A", expect.any(Object), true, null, expect.any(AbortSignal)));
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await waitFor(() => expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledWith("case-B", expect.any(Object), true, null, expect.any(AbortSignal)));
    fireEvent.click(screen.getByRole("row", { name: /Case A/ }));
    await waitFor(() => expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).toHaveBeenCalledTimes(3));
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeEnabled());
    await act(async () => {
      resolveB(buildKhktReadiness("case-B", { ready_to_attempt_render: false, blocked_reasons: ["inspection_folder_unavailable"] }));
      resolveOldA(buildKhktReadiness("case-A", { ready_to_attempt_render: false, blocked_reasons: ["template_binary_or_contract_unavailable"] }));
    });
    expect(screen.getByRole("button", { name: "Tạo Kế hoạch kiểm tra" })).toBeEnabled();
    expect(screen.queryByText(/Chưa thể tạo/)).not.toBeInTheDocument();
    expect(apiMocks.renderCaseInspectionPlan).not.toHaveBeenCalled();
  });

  it("keeps QĐKT blocked when the backend does not advertise a typed create contract", async () => {
    const qdkt = {
      ...buildKhktDocument(),
      checklist_key: "case:case-1:INSPECTION_QD_KT",
      label: "Quyết định kiểm tra",
      family_code: "INSPECTION_QD_KT",
      actions: [{ action_key: "create", label: "Tạo", available: false, disabled_reason: "Backend chưa mở typed create contract.", required_permissions: ["document.write"] }],
    };
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [qdkt] }));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(screen.queryByRole("button", { name: "Tạo Quyết định kiểm tra" })).not.toBeInTheDocument();
    expect(screen.getByText("Backend chưa mở typed create contract.")).toBeInTheDocument();
    expect(apiMocks.getCaseInspectionPlanRuntimeReadiness).not.toHaveBeenCalled();
    expect(apiMocks.renderTemplateDocx).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });

  it("does not open a late document binary after history navigation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace()); apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    let release!: (value: { blob: Blob }) => void;
    apiMocks.openCaseDocumentCurrentContent.mockImplementationOnce(() => new Promise(resolve => { release = resolve; }));
    renderApp(["/search"]); await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    fireEvent.click(screen.getByRole("button", { name: "Mở Quyết định cấp CC" }));
    fireEvent.click(screen.getByRole("row", { name: /Đổi địa chỉ/ }));
    await act(async () => release({ blob: new Blob(["late content"]) }));
    expect(window.open).not.toHaveBeenCalled(); expect(apiMocks.openCaseDocumentCurrentContent).toHaveBeenCalledTimes(1);
  });

  it.each([false, true])("does not open document A's late binary after same-event selection navigation (return A: %s)", async (returnToA) => {
    const base = buildCaseWorkspace(); const a = base.contextual_document_actions[1];
    const b = { ...a, checklist_key: "slot-B", document_id: "document-B", label: "Second document", original_filename: a.original_filename };
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace()); apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ contextual_document_actions: [a, b] }));
    apiMocks.getDocumentDetail.mockImplementation(async (id: string) => ({ document_id: id, family_code: a.family_code, case_id: "case-1", title: id === b.document_id ? "Only B detail" : "New A detail", variants: [], generation_runs: [] }));
    let release!: (value: { blob: Blob }) => void;
    apiMocks.openCaseDocumentCurrentContent.mockImplementationOnce(() => new Promise(resolve => { release = resolve; }));
    renderApp(["/search"]); await screen.findByText("HS-001"); fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    fireEvent.click(screen.getByRole("button", { name: "Mở Quyết định cấp CC" }));
    fireEvent.click(screen.getByRole("button", { name: "Chọn Second document" })); await screen.findByText("Only B detail");
    if (returnToA) { fireEvent.click(screen.getByRole("button", { name: "Chọn Quyết định cấp CC" })); await screen.findByText("New A detail"); }
    await act(async () => release({ blob: new Blob(["late A"]) }));
    expect(window.open).not.toHaveBeenCalled(); expect(apiMocks.openCaseDocumentCurrentContent).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: returnToA ? "Chọn Quyết định cấp CC" : "Chọn Second document" })).toHaveAttribute("aria-pressed", "true");
  });

  it("opens only the newest exact PCT binding when another round's binary arrives late", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const initial = buildCaseWorkspace({ inspection: {
      ...buildCaseWorkspace().inspection,
      approval_submissions: [
        { approval_submission_id: "pct-1", case_id: "case-1", stage: "PCT", round_no: 1, row_version: 1, completed_on: null },
        { approval_submission_id: "pct-2", case_id: "case-1", stage: "PCT", round_no: 2, row_version: 1, completed_on: null },
      ],
      approval_document_links: [
        { approval_submission_id: "pct-1", document_id: "pct-doc-a", binding_id: "link-a", stage: "PCT", round_no: 1 },
        { approval_submission_id: "pct-2", document_id: "pct-doc-b", binding_id: "link-b", stage: "PCT", round_no: 2 },
      ],
    } });
    apiMocks.getCaseWorkspace.mockResolvedValue(initial);
    let releaseFirst!: (value: { blob: Blob }) => void;
    apiMocks.openApprovalSubmissionDocumentCurrentContent
      .mockImplementationOnce(() => new Promise(resolve => { releaseFirst = resolve; }))
      .mockResolvedValueOnce({ blob: new Blob(["newest"]) });

    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    const openFirst = await screen.findByRole("button", { name: "Mở tài liệu pct-doc-a của PCT lần 1" });
    fireEvent.click(openFirst);
    fireEvent.click(screen.getByRole("button", { name: "Mở tài liệu pct-doc-b của PCT lần 2" }));
    await waitFor(() => expect(window.open).toHaveBeenCalledTimes(1));
    expect(apiMocks.openApprovalSubmissionDocumentCurrentContent.mock.calls.map((call: unknown[]) => call.slice(0, 2))).toEqual([
      ["pct-1", "pct-doc-a"], ["pct-2", "pct-doc-b"],
    ]);
    await act(async () => releaseFirst({ blob: new Blob(["late"]) }));
    expect(window.open).toHaveBeenCalledTimes(1);
  });

  it("does not open a replaced Case A round binary after Case A → B → A", async () => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "planned" }));
    const approval = (caseId: string) => ({
      ...buildCaseWorkspace().inspection,
      approval_submissions: [{ approval_submission_id: `pct-${caseId}`, case_id: caseId, stage: "PCT", round_no: 1, row_version: 1, completed_on: null }],
      approval_document_links: [{ approval_submission_id: `pct-${caseId}`, document_id: `doc-${caseId}`, binding_id: `link-${caseId}`, stage: "PCT", round_no: 1 }],
    });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseWorkspace.mockImplementation(async (caseId: string) => buildCaseWorkspace({
      case_summary: { ...buildCaseWorkspace().case_summary, id: caseId }, inspection: approval(caseId),
    }));
    let release!: (value: { blob: Blob }) => void;
    apiMocks.openApprovalSubmissionDocumentCurrentContent.mockImplementationOnce(() => new Promise(resolve => { release = resolve; }));

    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Mở tài liệu doc-case-A của PCT lần 1" }));
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await screen.findByRole("button", { name: "Mở tài liệu doc-case-B của PCT lần 1" });
    fireEvent.click(screen.getByRole("row", { name: /Case A/ }));
    await screen.findByRole("button", { name: "Mở tài liệu doc-case-A của PCT lần 1" });
    await act(async () => release({ blob: new Blob(["late Case A"]) }));
    expect(window.open).not.toHaveBeenCalled();
    expect(apiMocks.openApprovalSubmissionDocumentCurrentContent).toHaveBeenCalledTimes(1);
  });

  it.each([403, 404, 409])("owns one CAPA document workspace and rejects stale cycle detail/error %s", async status => {
    const base = buildCaseWorkspace().contextual_document_actions[1];
    const documents = [1, 2].map(round => ({ ...base, checklist_key: `cycle-${round}:CAPA`, document_id: `document-capa-${round}`, family_code: `INSPECTION_CAPA_LAN_${round}`, label: `Đánh giá CAPA ${round}`, workflow_step: "Khắc phục", parent_scope: "capa_cycle", parent_id: `capa-${round}` }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ remediation: { cycles: [buildRemediationCycle(), buildRemediationCycle({ capa_cycle_id: "capa-2", round_no: 2, notes: "Cycle two" })] }, contextual_document_actions: documents }));
    let reject!: (error: Error) => void;
    apiMocks.getDocumentDetail.mockImplementation((id: string) => id === "document-capa-1"
      ? new Promise((_, fail) => { reject = fail; })
      : Promise.resolve({ document_id: id, family_code: "INSPECTION_CAPA_LAN_2", capa_cycle_id: "capa-2", case_id: "case-1", title: "Only cycle two detail", variants: [], generation_runs: [] }));
    const { container } = renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Báo cáo khắc phục" }));
    await screen.findByText("Chi tiết vòng khắc phục 2");
    const rows = container.querySelectorAll(".capa-cycle-table tbody tr");
    fireEvent.keyDown(rows[0], { key: "Enter" });
    fireEvent.click(await screen.findByRole("button", { name: "Chọn Đánh giá CAPA 1" }));
    await waitFor(() => expect(apiMocks.getDocumentDetail).toHaveBeenCalledTimes(1));
    expect(apiMocks.getDocumentDetail.mock.calls[0][0]).toBe("document-capa-1");
    fireEvent.keyDown(rows[1], { key: "Enter" });
    fireEvent.click(await screen.findByRole("button", { name: "Chọn Đánh giá CAPA 2" }));
    await screen.findByText("Only cycle two detail");
    await act(async () => reject(buildApiError("late cycle one", status)));
    expect(screen.queryByText(/late cycle one/)).not.toBeInTheDocument();
    expect(screen.getByText("Only cycle two detail")).toBeInTheDocument();
    expect(container.querySelectorAll(".remediation-document-column .document-workspace")).toHaveLength(1);
    expect(apiMocks.getDocumentDetail).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(screen.getByRole("button", { name: "Báo cáo khắc phục" }));
    expect(screen.getByText("Chi tiết vòng khắc phục 2")).toBeInTheDocument();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.submitCapaCycle).not.toHaveBeenCalled();
    expect(apiMocks.assessCapaCycle).not.toHaveBeenCalled();
  });

  it("opens current document binary for Mở and keeps metadata loading on Lịch sử", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getDocumentDetail.mockResolvedValue({
      document_id: "doc-cert-decision",
      family_code: "CERTIFICATE_DECISION",
      document_type_code: "CERTIFICATE_DECISION",
      title: "Quyết định cấp CC",
      legacy_entity_type: "inspection",
      case_id: "case-1",
      capa_cycle_id: null,
      certificate_id: null,
      business_eligibility_certificate_id: null,
      change_request_id: null,
      variants: [],
      generation_runs: [],
    });

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Xử lý/ }));
    fireEvent.click(screen.getByRole("button", { name: "Mở Quyết định cấp CC" }));

    await waitFor(() => {
      expect(apiMocks.openCaseDocumentCurrentContent).toHaveBeenCalledWith(
        "case-1",
        "doc-cert-decision",
        expect.objectContaining({ username: "operator.local", role: "inspector" }),
        true,
        null,
      );
    });
    expect(window.open).toHaveBeenCalledWith("blob:document-preview", "_blank", "noopener");
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Lịch sử Quyết định cấp CC" }));
    expect(await screen.findByText("Lịch sử tài liệu")).toBeInTheDocument();
    expect(apiMocks.getDocumentDetail).toHaveBeenCalledWith(
      "doc-cert-decision",
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true,
      null,
    );
  });

  it("renders inspection owners and keeps team editing blocked when structured read data is unavailable", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        inspection: {
          ...buildCaseWorkspace().inspection,
          plan_start_on: "2026-08-04",
          plan_end_on: "2026-08-05",
          planning_sheet_name: "KHKT-01",
          decision_document_hint: "QĐ-KT dự thảo",
          team_display_text: "Trưởng đoàn A; Thành viên B",
        },
      }),
    );

    const { container } = renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Kiểm tra/ }));

    expect(await screen.findByText("Kế hoạch kiểm tra")).toBeInTheDocument();
    expect(screen.getByText("Thực hiện & kết quả")).toBeInTheDocument();
    expect(screen.getByText("Đoàn kiểm tra")).toBeInTheDocument();
    expect(container.querySelectorAll(".inspection-workspace .detail-form-matrix")).toHaveLength(3);
    expect(container.querySelectorAll(".inspection-workflow-layout .document-workspace")).toHaveLength(1);
    expect(container.querySelector(".inspection-document-column")).toContainElement(screen.getByRole("table", { name: "Danh sách tài liệu liên quan" }));
    expect(container.querySelector(".inspection-date-fields")).toContainElement(screen.getByText("Ngày kiểm tra"));
    for (const field of ["Ngày kiểm tra", "Ngày viết báo cáo", "Số/Tham chiếu QĐKT", "Tiêu chuẩn áp dụng", "Đánh giá kết quả"]) {
      expect(screen.getAllByText(field).length).toBeGreaterThan(0);
    }
    expect(screen.getByRole("button", { name: "Sửa đoàn kiểm tra" })).toBeDisabled();
    expect(screen.getByText(/structured_read_unavailable/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Chỉnh sửa" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sửa Từ ngày kế hoạch", hidden: true })).not.toBeVisible();
    expect(screen.getByRole("button", { name: "Sửa Đến ngày kế hoạch", hidden: true })).not.toBeVisible();
    fireEvent.click(screen.getByText("Thông tin kế hoạch"));
    expect(screen.getByRole("button", { name: "Sửa Từ ngày kế hoạch" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Sửa Đến ngày kế hoạch" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Sửa các đợt kiểm tra" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sửa Kết quả kiểm tra" })).toBeInTheDocument();
    const stageViewport = container.querySelector<HTMLElement>(".event-step-content")!;
    stageViewport.scrollTop = 126;
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    expect(await screen.findByRole("region", { name: "Kết quả xử lý hồ sơ" })).toBeVisible();
    expect(stageViewport.scrollTop).toBe(0);
    expect(apiMocks.upsertInspectionPlan).not.toHaveBeenCalled();
    expect(apiMocks.upsertInspectionOutcome).not.toHaveBeenCalled();
  });

  it("lets the operator edit only CaseApplication owner fields and cancel back to authoritative values", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    const { container } = renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    expect(container.querySelector(".case-application-grid.detail-form-matrix")).not.toBeNull();
    for (const field of ["Ngày nộp", "Mã hồ sơ", "Loại kiểm tra", "GxP", "Dây chuyền", "Tiêu chuẩn áp dụng", "Năm mở hồ sơ", "Trạng thái hồ sơ"]) {
      expect(screen.getAllByText(field).length).toBeGreaterThan(0);
    }
    expect(screen.queryByRole("button", { name: "Chỉnh sửa" })).not.toBeInTheDocument();
    await activateInlineEditor("Sửa Mã hồ sơ");

    expect(screen.queryByLabelText("Ngày nộp")).not.toBeInTheDocument();
    expect(await screen.findByLabelText("Mã hồ sơ")).toHaveValue("HS-001");
    expect(screen.queryByLabelText("Tham chiếu hồ sơ")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Người nộp hồ sơ")).not.toBeInTheDocument();
    const dossierCodeInput = screen.getByLabelText("Mã hồ sơ");
    const inlineField = dossierCodeInput.closest(".editable-detail-value");
    expect(inlineField?.querySelector(".detail-value-slot .editable-detail-actions")).not.toBeNull();
    expect(inlineField?.querySelector(":scope > .editable-detail-actions")).toBeNull();
    fireEvent.change(dossierCodeInput, { target: { value: "HS-EDIT-DRAFT" } });
    fireEvent.keyDown(dossierCodeInput, { key: "Escape" });

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    expect(screen.queryByLabelText("Mã hồ sơ")).not.toBeInTheDocument();
    expect(apiMocks.upsertCaseApplication).not.toHaveBeenCalled();
  });

  it("supports keyboard-first field activation with Enter without exposing section-wide edit mode", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    const activator = screen.getByRole("button", { name: "Sửa Mã hồ sơ" });
    activator.focus();
    await act(async () => { fireEvent.keyDown(activator, { key: "Enter" }); });

    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("HS-001");
    expect(screen.queryByRole("button", { name: "Chỉnh sửa" })).not.toBeInTheDocument();
    await flushSearchUrlSync();
  });

  it("creates a new CAPA cycle from the Khắc phục tab, refreshes only case workspace, and selects the created round", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          case_summary: {
            ...buildCaseWorkspace().case_summary,
            row_version: 8,
            state: "inspection_completed",
          },
          remediation: {
            cycles: [],
            actions: buildCapaActions(buildCapaAction("create_capa_cycle", true, { expected_version: 8 })),
          },
        }),
      )
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          case_summary: {
            ...buildCaseWorkspace().case_summary,
            row_version: 8,
            state: "inspection_completed",
          },
          remediation: {
            cycles: [buildRemediationCycle({ capa_cycle_id: "capa-2", row_version: 1, round_no: 1, requested_on: "2026-09-02", notes: "Yêu cầu vòng 1" })],
            actions: buildCapaActions(
              buildCapaAction("create_capa_cycle", false, { reason_code: "latest_cycle_not_rejected" }),
              buildCapaAction("submit_capa_cycle:capa-2", true, { expected_version: 1 }),
              buildCapaAction("update_capa_cycle:capa-2", true, { expected_version: 1 }),
            ),
          },
        }),
      );
    apiMocks.createCapaCycle.mockResolvedValue({
      capa_cycle_id: "capa-2",
      case_id: "case-1",
      row_version: 1,
      round_no: 1,
      requested_on: "2026-09-02",
      submitted_on: null,
      assessed_on: null,
      assessor_user_id: null,
      assessor_name: null,
      result: null,
      status: "requested",
      notes: "Yêu cầu vòng 1",
      audit_event_id: "audit-capa-1",
    });

    const { container } = renderApp(["/search?event_tab=Kh%E1%BA%AFc+ph%E1%BB%A5c"]);

    expect(await screen.findByText("Lịch sử khắc phục")).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Thêm vòng khắc phục" })); });
    fireEvent.change(screen.getByLabelText("Ngày yêu cầu"), { target: { value: "2026-09-02" } });
    fireEvent.change(screen.getByLabelText("Ghi chú"), { target: { value: "Yêu cầu vòng 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Tạo vòng khắc phục" }));

    await waitFor(() => {
      expect(apiMocks.createCapaCycle).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.createCapaCycle).toHaveBeenCalledWith(
      "case-1",
      {
        expected_case_version: 8,
        incoming_reference: null,
        requested_on: "2026-09-02",
        notes: "Yêu cầu vòng 1",
      },
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true,
      null,
    );
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Chi tiết vòng khắc phục 1")).toBeInTheDocument();
    expect(screen.getAllByText("Yêu cầu vòng 1").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Ghi nhận tiếp nhận" })).toBeInTheDocument();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("updates a requested CAPA cycle with cycle row_version and preserves unsaved draft on 409 conflict", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        case_summary: {
          ...buildCaseWorkspace().case_summary,
          state: "inspection_completed",
        },
        remediation: {
          cycles: [buildRemediationCycle({ capa_cycle_id: "capa-1", row_version: 4, notes: "Bản nháp cũ" })],
          actions: buildCapaActions(buildCapaAction("update_capa_cycle:capa-1", true, { expected_version: 4 })),
        },
      }),
    );
    apiMocks.updateCapaCycle.mockRejectedValue(
      buildApiError("Stale CAPA cycle update. Expected version 4, current version is 5.", 409),
    );

    renderApp(["/search?event_tab=Kh%E1%BA%AFc+ph%E1%BB%A5c"]);

    expect(await screen.findByText("Chi tiết vòng khắc phục 1")).toBeInTheDocument();
    await activateInlineEditor("Sửa Ghi chú");
    fireEvent.change(screen.getByLabelText("Ghi chú khắc phục"), { target: { value: "Bản nháp mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Ghi chú" }));

    await waitFor(() => {
      expect(apiMocks.updateCapaCycle).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.updateCapaCycle).toHaveBeenCalledWith(
      "capa-1",
      {
        expected_version: 4,
        notes: "Bản nháp mới",
      },
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true,
      null,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể lưu vì vòng khắc phục đã bị thay đổi hoặc hồ sơ đã ở trạng thái kết thúc. Bản nháp và phiên bản cũ được giữ lại. Hủy sửa hoặc chọn lại vòng để xem dữ liệu mới trước khi thử lại.",
    );
    expect(screen.getByLabelText("Ghi chú khắc phục")).toHaveValue("Bản nháp mới");
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("submits a requested CAPA cycle without refetching master search and keeps the Khắc phục tab active", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          case_summary: {
            ...buildCaseWorkspace().case_summary,
            state: "inspection_completed",
          },
          remediation: {
            cycles: [buildRemediationCycle({ capa_cycle_id: "capa-1", row_version: 2 })],
            actions: buildCapaActions(buildCapaAction("submit_capa_cycle:capa-1", true, { expected_version: 2 })),
          },
        }),
      )
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          case_summary: {
            ...buildCaseWorkspace().case_summary,
            state: "inspection_completed",
          },
          remediation: {
            cycles: [buildRemediationCycle({ capa_cycle_id: "capa-1", row_version: 3, submitted_on: "2026-09-05", status: "submitted", notes: "Đã nhận hồ sơ" })],
            actions: buildCapaActions(buildCapaAction("assess_capa_cycle:capa-1", true, { expected_version: 3 })),
          },
        }),
      );
    apiMocks.submitCapaCycle.mockResolvedValue({
      capa_cycle_id: "capa-1",
      case_id: "case-1",
      row_version: 3,
      round_no: 1,
      requested_on: "2026-08-07",
      submitted_on: "2026-09-05",
      assessed_on: null,
      assessor_user_id: null,
      assessor_name: null,
      result: null,
      status: "submitted",
      notes: "Đã nhận hồ sơ",
      audit_event_id: "audit-capa-submit",
    });

    renderApp(["/search?event_tab=Kh%E1%BA%AFc+ph%E1%BB%A5c"]);

    expect(await screen.findByText("Chi tiết vòng khắc phục 1")).toBeInTheDocument();
    // Complete each controlled-input commit before dispatching the next edit.
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Ngày ghi nhận tiếp nhận"), { target: { value: "2026-09-05" } });
    });
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Ghi chú thao tác khắc phục"), { target: { value: "Đã nhận hồ sơ" } });
    });
    const submitButton = screen.getByRole("button", { name: "Ghi nhận tiếp nhận" });
    expect(screen.getByLabelText("Ngày ghi nhận tiếp nhận")).toHaveValue("2026-09-05");
    expect(submitButton).toBeEnabled();
    fireEvent.click(submitButton);

    await waitFor(() => {
      expect(apiMocks.submitCapaCycle).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.submitCapaCycle).toHaveBeenCalledWith(
      "capa-1",
      {
        expected_version: 2,
        submitted_on: "2026-09-05",
        notes: "Đã nhận hồ sơ",
      },
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true,
      null,
    );
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText("Đã tiếp nhận khắc phục").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Báo cáo khắc phục/ })).toHaveAttribute("aria-current", "step");
  });

  it("surfaces assess permission errors clearly and sends only the canonical assess payload", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        case_summary: {
          ...buildCaseWorkspace().case_summary,
          state: "inspection_completed",
        },
        remediation: {
          cycles: [buildRemediationCycle({ capa_cycle_id: "capa-1", row_version: 3, submitted_on: "2026-09-05", status: "submitted", notes: "Đã nhận hồ sơ" })],
          // The projection was fresh when the command was rendered; the mocked
          // 403 proves mutation enforcement remains authoritative after that.
          actions: buildCapaActions(buildCapaAction("assess_capa_cycle:capa-1", true, { expected_version: 3 })),
        },
      }),
    );
    apiMocks.assessCapaCycle.mockRejectedValue(buildApiError("User is missing required permission: capa.assess", 403));

    renderApp(["/search?event_tab=Kh%E1%BA%AFc+ph%E1%BB%A5c"]);

    expect(await screen.findByText("Chi tiết vòng khắc phục 1")).toBeInTheDocument();
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Ngày đánh giá khắc phục"), { target: { value: "2026-09-06" } });
    });
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Kết quả đánh giá khắc phục"), { target: { value: "accepted" } });
    });
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Ghi chú thao tác khắc phục"), { target: { value: "Đạt yêu cầu" } });
    });
    const assessButton = screen.getByRole("button", { name: "Đánh giá" });
    expect(screen.getByLabelText("Ngày đánh giá khắc phục")).toHaveValue("2026-09-06");
    expect(screen.getByLabelText("Kết quả đánh giá khắc phục")).toHaveValue("accepted");
    expect(assessButton).toBeEnabled();
    fireEvent.click(assessButton);

    await waitFor(() => {
      expect(apiMocks.assessCapaCycle).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.assessCapaCycle).toHaveBeenCalledWith(
      "capa-1",
      {
        expected_version: 3,
        assessed_on: "2026-09-06",
        result: "accepted",
        notes: "Đạt yêu cầu",
      },
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true,
      null,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Bạn không có quyền thực hiện thao tác này.");
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
  });

  it.each([
    { trigger: "timer", operation: "plan" },
    { trigger: "window-focus", operation: "plan" },
    { trigger: "visibility", operation: "approval" },
    { trigger: "timer", operation: "transition" },
    { trigger: "timer", operation: "reassessment" },
  ] as const)("expires an idle $operation session on $trigger and rejects its late completion", async ({ trigger, operation }) => {
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => operation === "reassessment" && item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ transition_actions: [{ action_key: "expiry-transition", label: "Expiry transition", target_state: "certified", available: true, expected_version: 8, reason_code: null, required_permissions: [] }], inspection: {
      ...buildCaseWorkspace().inspection,
      approval_submissions: [{ approval_submission_id: "pct-session", case_id: "case-1", row_version: 2, stage: "PCT", round_no: 1, completed_on: null }],
      approval_actions: [{ action_key: "complete_approval:pct-session", available: true, expected_version: 2, label: "Hoàn tất PCT", required_permissions: [] }],
    } }));
    let resolveSave!: (value: Record<string, unknown>) => void;
    const mutation = operation === "plan" ? apiMocks.upsertInspectionPlan : operation === "transition" ? apiMocks.transitionCase : operation === "reassessment" ? apiMocks.createInspectionCase : apiMocks.completeInspectionApprovalSubmission;
    mutation.mockImplementation(() => new Promise(resolve => { resolveSave = resolve; }));
    const view = await renderOidcSearch();
    await act(async () => { view.credentialCallback({ credential: "synthetic-A" }); });
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    await flushSearchUrlSync();
    const now = Date.now();
    // Refresh installs a short-lived credential while retaining the same Case.
    const expiryTimers: (() => void)[] = [];
    const schedule = window.setTimeout.bind(window);
    const timerSpy = vi.spyOn(window, "setTimeout").mockImplementation((handler, delay, ...args) => {
      if (delay === 90_000 && typeof handler === "function") expiryTimers.push(handler as () => void);
      return schedule(handler, delay, ...args);
    });
    const clock = vi.spyOn(Date, "now").mockReturnValue(now);
    try {
      oidcMocks.isOidcSessionValid.mockImplementation(session => Boolean(session && session.expires_at_epoch_seconds * 1000 - Date.now() > 30_000));
      oidcMocks.decodeOidcCredential.mockReturnValue({ token: "synthetic-short", subject: "synthetic-A", email: null, name: null, expires_at_epoch_seconds: (now + 120_000) / 1000 });
      await act(async () => { view.credentialCallback({ credential: "synthetic-short" }); });
      await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
      fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
      await flushSearchUrlSync();
      if (operation === "plan") {
        await activateInlineEditor("Sửa Số/Tham chiếu QĐKT");
        fireEvent.change(screen.getByLabelText("Số/Tham chiếu QĐKT"), { target: { value: "Pending before expiry" } });
        fireEvent.click(screen.getByRole("button", { name: "Lưu Số/Tham chiếu QĐKT" }));
      } else if (operation === "transition") {
        fireEvent.change(screen.getByLabelText("Lý do chuyển trạng thái"), { target: { value: "Pending intent" } });
        fireEvent.click(screen.getByRole("button", { name: "Expiry transition" }));
      } else if (operation === "reassessment") {
        fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
        fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
      } else {
        fireEvent.change(screen.getByLabelText("Ngày hoàn tất trình"), { target: { value: "2026-10-31" } });
        fireEvent.click(screen.getByRole("button", { name: "Hoàn tất PCT" }));
      }
      expect(mutation).toHaveBeenCalledOnce();
      const reads = apiMocks.getCaseWorkspace.mock.calls.length;
      clock.mockReturnValue(now + 90_001);
      if (trigger === "timer") {
        expect(expiryTimers).toHaveLength(1);
        await act(async () => { expiryTimers[0](); });
      }
      else if (trigger === "window-focus") {
        await act(async () => { window.dispatchEvent(new Event("focus")); });
      } else await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
      expect(screen.queryByLabelText("Số/Tham chiếu QĐKT")).not.toBeInTheDocument();
      expect(screen.queryByLabelText("Ngày hoàn tất trình")).not.toBeInTheDocument();
      expect(screen.queryByLabelText("Lý do chuyển trạng thái")).not.toBeInTheDocument();
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Đăng xuất" })).not.toBeInTheDocument();
      expect(clearOidcSession).toHaveBeenCalled();
      await act(async () => { resolveSave({ case_id: "case-1", row_version: 4 }); });
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(reads);
      expect(mutation).toHaveBeenCalledOnce();
    } finally {
      view.unmount();
      timerSpy.mockRestore();
      clock.mockRestore();
    }
  });

  it("does not let an old expiry callback clear a refreshed session or act after unmount", async () => {
    const view = await renderOidcSearch();
    const now = Date.now();
    const callbacks: (() => void)[] = [];
    const schedule = window.setTimeout.bind(window);
    const timerSpy = vi.spyOn(window, "setTimeout").mockImplementation((handler, delay, ...args) => {
      if ((delay === 30_000 || delay === 90_000) && typeof handler === "function") callbacks.push(handler as () => void);
      return schedule(handler, delay, ...args);
    });
    const clock = vi.spyOn(Date, "now").mockReturnValue(now);
    try {
      oidcMocks.isOidcSessionValid.mockImplementation(session => Boolean(session && session.expires_at_epoch_seconds * 1000 - Date.now() > 30_000));
      oidcMocks.decodeOidcCredential.mockImplementation((token: string) => ({ token, subject: "synthetic-A", email: null, name: null, expires_at_epoch_seconds: (now + (token === "first" ? 60_000 : 120_000)) / 1000 }));
      await act(async () => { view.credentialCallback({ credential: "first" }); });
      await act(async () => { view.credentialCallback({ credential: "refreshed" }); });
      expect(callbacks).toHaveLength(2);
      clock.mockReturnValue(now + 30_001);
      await act(async () => { callbacks[0](); window.dispatchEvent(new Event("focus")); });
      expect(screen.getByRole("button", { name: "Đăng xuất" })).toBeInTheDocument();
      expect(window.sessionStorage.getItem("gxp-operator-shell-oidc")).toBeNull();
      expect(window.localStorage.getItem("gxp-operator-shell-oidc")).toBeNull();
      const clears = vi.mocked(clearOidcSession).mock.calls.length;
      view.unmount();
      clock.mockReturnValue(now + 90_001);
      callbacks[1]();
      expect(clearOidcSession).toHaveBeenCalledTimes(clears);
    } finally {
      view.unmount(); timerSpy.mockRestore(); clock.mockRestore();
    }
  });

  it.each([1, 2])("preserves selected history and draft when the same canonical master row is activated %s times", async activations => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "planned" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({ case_summary: { ...buildCaseWorkspace().case_summary, id } }));
    const { container } = renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-B"));
    await activateInlineEditor("Sửa Mã hồ sơ");
    fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Unsaved B dossier" } });
    const reads = apiMocks.getCaseWorkspace.mock.calls.length;
    const master = container.querySelector<HTMLTableRowElement>(".facility-table tbody tr")!;
    for (let i = 0; i < activations; i++) fireEvent.click(master);
    await flushSearchUrlSync();
    expect(screen.getByRole("row", { name: /Case B/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Unsaved B dossier");
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(reads);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledOnce();
    expect(apiMocks.upsertCaseApplication).not.toHaveBeenCalled();
  });

  it.each(["success", "conflict"] as const)("keeps a replaced transition %s from refreshing Case A after A → B → A", async result => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "planned" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({
      case_summary: { ...buildCaseWorkspace().case_summary, id },
      inspection: { ...buildCaseWorkspace().inspection, plan_decision_reference: `Plan ${id}` },
      transition_actions: [{ action_key: "transition-test", label: "Transition test", target_state: "planned", available: true, expected_version: 8, reason_code: null, required_permissions: [] }],
    }));
    let resolve!: (value: Record<string, unknown>) => void;
    let reject!: (value: Error) => void;
    apiMocks.transitionCase.mockImplementation(() => new Promise((yes, no) => { resolve = yes; reject = no; }));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Transition test" }));
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-B"));
    fireEvent.click(screen.getByRole("row", { name: /Case A/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-A"));
    const reads = apiMocks.getCaseWorkspace.mock.calls.length;
    await act(async () => { if (result === "success") resolve({ case_id: "case-A", row_version: 9 }); else reject(buildApiError("Old conflict", 409)); });
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(reads);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledOnce();
    if (result === "success") {
      expect(screen.getByRole("alert")).toHaveTextContent("Chưa xác minh");
      expect(screen.getByRole("button", { name: "Transition test" })).toBeDisabled();
    } else expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("serializes reassessment form submissions even before React commits pending state", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createInspectionCase.mockImplementation(() => new Promise(() => {}));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    const dialog = screen.getByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    const form = within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }).closest("form")!;
    act(() => { fireEvent.submit(form); fireEvent.submit(form); });
    expect(apiMocks.createInspectionCase).toHaveBeenCalledOnce();
    await flushSearchUrlSync();
  });

  it("does not expose reassessment activation before the initial history owner is selected", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    const snapshots: boolean[] = [];
    contextCommit.observe.mockImplementation(() => {
      const action = document.querySelector<HTMLButtonElement>('button[aria-label="Tái đánh giá"]');
      if (document.querySelector('.history-table tbody tr[aria-selected]') && action && !action.disabled) snapshots.push(Boolean(document.querySelector('.history-table tbody tr[aria-selected="true"]')));
    });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    expect(snapshots.length).toBeGreaterThan(0);
    expect(snapshots.every(Boolean)).toBe(true);
  });

  it("keeps backend-authorized creation without a source when the history is empty", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [], action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.createInspectionCase.mockRejectedValue(buildApiError("Controlled create rejection", 409));
    renderApp(["/search"]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Tái đánh giá" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Không chọn hồ sơ nguồn")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Tiêu chuẩn áp dụng"), { target: { value: "User entered standard" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
    await within(dialog).findByRole("alert");
    expect(apiMocks.createInspectionCase.mock.calls[0][1]).toEqual(expect.objectContaining({ source_case_id: null, applicable_standard: "User entered standard", production_line_id: "line-uuid-1" }));
    expect(apiMocks.createInspectionCase).toHaveBeenCalledOnce();
    expect(within(dialog).getByLabelText("Tiêu chuẩn áp dụng")).toHaveValue("User entered standard");
  });

  it("contains reassessment keyboard and programmatic focus, including pending with no enabled control", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createInspectionCase.mockImplementation(() => new Promise(() => {}));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    const trigger = screen.getByRole("button", { name: "Tái đánh giá" });
    trigger.focus(); fireEvent.click(trigger);
    const dialog = screen.getByRole("dialog");
    const input = within(dialog).getByLabelText("Tiêu chuẩn áp dụng");
    const cancel = within(dialog).getByRole("button", { name: "Hủy" });
    expect(input).toHaveFocus();
    cancel.focus(); fireEvent.keyDown(cancel, { key: "Tab" });
    expect(input).toHaveFocus();
    fireEvent.keyDown(input, { key: "Tab", shiftKey: true });
    expect(cancel).toHaveFocus();
    const background = screen.getByPlaceholderText("Lọc theo tên...");
    background.focus(); expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
    expect(dialog).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(dialog).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(apiMocks.createInspectionCase).toHaveBeenCalledOnce();
    await flushSearchUrlSync();
  });

  it("closes a reassessment intent when its explicitly selected source Case changes", async () => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "closed" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history, action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({ case_summary: { ...buildCaseWorkspace().case_summary, id } }));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    fireEvent.change(within(screen.getByRole("dialog")).getByLabelText("Tiêu chuẩn áp dụng"), { target: { value: "Draft for A" } });
    // External history navigation is possible even while a modal is open.
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await flushSearchUrlSync();
    expect(screen.queryByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" })).not.toBeInTheDocument();
    expect(apiMocks.createInspectionCase).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    const dialog = screen.getByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    expect(within(dialog).getByLabelText("Tiêu chuẩn áp dụng")).toHaveValue("");
  });

  it("does not let an old reassessment readback reset externally selected tabs or select the created Case", async () => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "closed" }));
    const ready = buildWorkspace({ history, action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    let resolveRead!: (value: ReturnType<typeof buildWorkspace>) => void;
    apiMocks.getFacilityWorkspace.mockResolvedValue(ready).mockResolvedValueOnce(ready).mockImplementationOnce(() => new Promise(resolve => { resolveRead = resolve; }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({ case_summary: { ...buildCaseWorkspace().case_summary, id } }));
    apiMocks.createInspectionCase.mockResolvedValue({ case_id: "created-from-A" });
    render(<MemoryRouter initialEntries={["/search"]}><SearchRouteNavigator to="/search?gxp_type=GMP&result_key=site-1%3AGMP%3AA&history_id=case-B&facility_tab=Thông+tin+chung" /><App /></MemoryRouter>);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: "Đi tới ngữ cảnh khác" }));
    await flushSearchUrlSync();
    await act(async () => resolveRead(ready));
    await screen.findByRole("row", { name: /Case B/ });
    expect(screen.getByRole("row", { name: /Case B/ })).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.getCaseWorkspace.mock.calls.every(call => call[0] !== "created-from-A")).toBe(true);
    expect(screen.getByRole("tab", { name: "Thông tin chung" })).toHaveAttribute("aria-selected", "true");
  });

  it.each(["success", "failure"])("fences an in-flight reassessment through source A → B → A and reconciles %s safely", async result => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "closed" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history, action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_reassessment_case" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({ case_summary: { ...buildCaseWorkspace().case_summary, id } }));
    let resolve!: (value: Record<string, unknown>) => void;
    let reject!: (value: Error) => void;
    apiMocks.createInspectionCase.mockImplementation(() => new Promise((yes, no) => { resolve = yes; reject = no; }));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    fireEvent.change(within(screen.getByRole("dialog")).getByLabelText("Tiêu chuẩn áp dụng"), { target: { value: "Original A standard" } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" }));
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-B"));
    fireEvent.click(screen.getByRole("row", { name: /Case A/ }));
    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-A"));
    fireEvent.click(screen.getByRole("button", { name: "Tái đánh giá" }));
    const dialog = screen.getByRole("dialog", { name: "Tạo hồ sơ tái đánh giá" });
    const standard = within(dialog).getByLabelText("Tiêu chuẩn áp dụng");
    expect(standard).toHaveValue("Original A standard");
    expect(standard).toHaveAttribute("readonly");
    expect(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Hủy" })).toBeDisabled();
    fireEvent.change(standard, { target: { value: "New A draft" } });
    expect(standard).toHaveValue("Original A standard");
    await act(async () => {
      if (result === "success") resolve({ case_id: "created-from-old-A" });
      else reject(buildApiError("Old create rejected", 409));
    });
    if (result === "success") {
      expect(await within(dialog).findByRole("status")).toHaveTextContent("Chưa xác minh kết quả tạo hồ sơ tái đánh giá");
      expect(standard).toHaveAttribute("readonly");
      expect(within(dialog).getByRole("button", { name: "Tạo hồ sơ tái đánh giá" })).toBeDisabled();
    } else {
      await waitFor(() => expect(standard).not.toHaveAttribute("readonly"));
      fireEvent.change(standard, { target: { value: "New A draft" } });
      expect(standard).toHaveValue("New A draft");
    }
    expect(apiMocks.createInspectionCase).toHaveBeenCalledOnce();
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledOnce();
  });

  it("reads back a current evaluation-scope command exactly once using its reviewed version", async () => {
    const scope = { id: "scope-1", row_version: 3, editable: true, summary_source: "canonical_projection", summary_text: "Original canonical scope", limitation_text: null, blocks: [{ id: "block-1", ordinal: 1, name: "Scope one", note: null, selections: [], unkeyed_entries: [] }], taxonomy_nodes: [] };
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(buildCaseWorkspace({ evaluation_scope: scope }))
      .mockResolvedValue(buildCaseWorkspace({ evaluation_scope: { ...scope, row_version: 4, summary_text: "Confirmed canonical scope", limitation_text: "Reviewed scope" } }));
    apiMocks.upsertEvaluationScope.mockResolvedValue({ row_version: 4 });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    await flushSearchUrlSync();
    fireEvent.click(screen.getByRole("button", { name: "Sửa phạm vi" }));
    fireEvent.change(await screen.findByLabelText("Giới hạn"), { target: { value: "Reviewed scope" } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /^Lưu$/ }));
    await screen.findByText("Confirmed canonical scope");
    expect(apiMocks.upsertEvaluationScope).toHaveBeenCalledWith("case-1", { expected_version: 3, limitation_text: "Reviewed scope", blocks: [{ name: "Scope one", note: null, selections: [] }] }, expect.any(Object), true, null);
    expect(apiMocks.upsertEvaluationScope).toHaveBeenCalledOnce();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it.each((["scope", "certificate", "khkt"] as const).flatMap(operation =>
    (["success", 403, 409, 503] as const).map(outcome => ({ operation, outcome })),
  ))("does not adopt a replaced $operation command owner after external Case A → B → A ($outcome)", async ({ operation, outcome }) => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "awaiting_certificate_decision" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseInspectionPlanRuntimeReadiness.mockImplementation(async (id: string) => ({ case_id: id, family_code: "INSPECTION_KE_HOACH_KT", gxp_type: "GMP", canonical_input_status: "ready", template_binary_status: "ready", inspection_folder_status: "ready", ready_to_attempt_render: true, blocked_reasons: [] }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({
      case_summary: { ...buildCaseWorkspace().case_summary, id },
      inspection: { ...buildCaseWorkspace().inspection, plan_decision_reference: `Plan ${id}` },
      evaluation_scope: { id: `scope-${id}`, row_version: 3, editable: true, summary_source: "canonical_projection", summary_text: `Scope ${id}`, limitation_text: null, blocks: [{ id: `block-${id}`, ordinal: 1, name: "Canonical scope", note: null, selections: [], unkeyed_entries: [] }], taxonomy_nodes: [] },
      certificate_issue_readiness: { action_key: "issue_certificate", label: "Cấp chứng nhận GxP", available: true, reason_code: null, required_permissions: ["certificate.issue"], certificate_type: "GMP", issuance_basis: "inspection_case" },
      contextual_document_actions: [{ ...buildCaseWorkspace().contextual_document_actions[0], checklist_key: `case:${id}:INSPECTION_KE_HOACH_KT`, family_code: "INSPECTION_KE_HOACH_KT", label: "Kế hoạch kiểm tra", workflow_step: "Kiểm tra", parent_id: id, actions: [{ action_key: "create", label: "Tạo", available: true, disabled_reason: null, required_permissions: ["document.write"], family_code: "INSPECTION_KE_HOACH_KT", parent_scope: "case", parent_id: id, create_endpoint: `/cases/${id}/documents/inspection-ke-hoach-kt/render`, create_http_method: "POST", create_input_readiness: "CANONICAL_INPUT_READY", create_input_blocked_reason: null }] }],
    }));
    let resolveSave!: (value: Record<string, unknown>) => void;
    let rejectSave!: (error: Error) => void;
    const mutation = { scope: apiMocks.upsertEvaluationScope, certificate: apiMocks.issueGxpCertificate, khkt: apiMocks.renderCaseInspectionPlan }[operation];
    mutation.mockImplementation(() => new Promise((resolve, reject) => { resolveSave = resolve; rejectSave = reject; }));
    let navigate!: ReturnType<typeof useNavigate>;
    function NavigationControl() { navigate = useNavigate(); return null; }
    render(<MemoryRouter initialEntries={["/search?gxp_type=GMP&history_id=case-A"]}><NavigationControl /><App /></MemoryRouter>);
    await screen.findByText("HS-001");
    if (operation === "scope") {
      fireEvent.click(screen.getByRole("button", { name: "Sửa phạm vi" }));
      fireEvent.change(screen.getByLabelText("Giới hạn"), { target: { value: "Old A scope draft" } });
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /^Lưu$/ }));
    } else if (operation === "certificate") {
      fireEvent.click(screen.getByRole("button", { name: "Cấp chứng nhận GPs" }));
      fireEvent.click(screen.getByRole("button", { name: "Cấp chứng nhận GxP" }));
      fireEvent.change(screen.getByLabelText("Số GCN"), { target: { value: "OLD-A" } });
      fireEvent.click(screen.getByRole("button", { name: /^Cấp giấy chứng nhận$/ }));
    } else {
      fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
      const create = await screen.findByRole("button", { name: "Tạo Kế hoạch kiểm tra" });
      await waitFor(() => expect(create).toBeEnabled());
      fireEvent.click(create);
    }
    expect(mutation).toHaveBeenCalledOnce();
    if (operation === "scope") expect(mutation.mock.calls[0]).toEqual(["case-A", expect.objectContaining({ expected_version: 3, limitation_text: "Old A scope draft" }), expect.any(Object), true, null]);
    else if (operation === "certificate") expect(mutation.mock.calls[0]).toEqual(["site-1", expect.objectContaining({ case_id: "case-A", certificate_number: "OLD-A", scopes: [] }), expect.any(Object), true, null]);
    else expect(mutation.mock.calls[0]).toEqual(["/cases/case-A/documents/inspection-ke-hoach-kt/render", {}, expect.any(Object), true, null]);
    await flushSearchUrlSync();
    // External URL/Back navigation is possible even while a modal makes page controls inert.
    await act(async () => navigate("/search?gxp_type=GMP&history_id=case-B&event_tab=Kiểm+tra"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-B"));
    await act(async () => navigate("/search?gxp_type=GMP&history_id=case-A&event_tab=Kiểm+tra"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-A"));
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(3);
    await activateInlineEditor("Sửa Số/Tham chiếu QĐKT");
    fireEvent.change(screen.getByLabelText("Số/Tham chiếu QĐKT"), { target: { value: "New A unsaved draft" } });
    const facilityReads = apiMocks.getFacilityWorkspace.mock.calls.length;
    await act(async () => {
      if (outcome === "success") resolveSave({ case_id: "case-A", certificate_id: "certificate-old-A", row_version: 4 });
      else rejectSave(buildApiError("Old A command failure", outcome));
    });
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(3);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(facilityReads);
    expect(screen.getByLabelText("Số/Tham chiếu QĐKT")).toHaveValue("New A unsaved draft");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(mutation).toHaveBeenCalledOnce();
  });

  it.each(["plan", "approval", "application", "assessment", "capa"] as const)("does not start a replaced %s command's readback after Case A → B → A", async operation => {
    const history = ["A", "B"].map(suffix => ({ id: `case-${suffix}`, source_type: "case", reference_code: `KT-${suffix}`, event_type: `Case ${suffix}`, gxp_type: "GMP", standard: "WHO-GMP", occurred_on: "2026-10-01", state: "inspection_scheduled" }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history }));
    apiMocks.getCaseWorkspace.mockImplementation(async (id: string) => buildCaseWorkspace({
      case_summary: { ...buildCaseWorkspace().case_summary, id },
      remediation: { cycles: [], actions: [buildCapaAction("create_capa_cycle", true)] },
      inspection: { ...buildCaseWorkspace().inspection, plan_decision_reference: `Plan ${id}`, approval_actions: [{ action_key: "create_approval_pct", available: true, expected_version: null, label: "Tạo trình PCT", reason_code: null, required_permissions: [] }] },
    }));
    let resolveSave!: (value: Record<string, unknown>) => void;
    const mutation = { plan: apiMocks.upsertInspectionPlan, approval: apiMocks.createInspectionApprovalSubmission, application: apiMocks.upsertCaseApplication, assessment: apiMocks.upsertCaseAssessment, capa: apiMocks.createCapaCycle }[operation];
    mutation.mockImplementation(() => new Promise(resolve => { resolveSave = resolve; }));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    if (operation === "plan") {
      await activateInlineEditor("Sửa Số/Tham chiếu QĐKT");
      fireEvent.change(screen.getByLabelText("Số/Tham chiếu QĐKT"), { target: { value: "A draft" } });
      fireEvent.click(screen.getByRole("button", { name: "Lưu Số/Tham chiếu QĐKT" }));
    } else if (operation === "approval") fireEvent.click(screen.getByRole("button", { name: "Tạo trình PCT" }));
    else if (operation === "capa") {
      fireEvent.click(screen.getByRole("button", { name: "Báo cáo khắc phục" }));
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Thêm vòng khắc phục" })); });
      fireEvent.click(screen.getByRole("button", { name: "Tạo vòng khắc phục" }));
    } else {
      fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
      const field = operation === "application" ? "Mã hồ sơ" : "Kết quả thẩm định";
      await activateInlineEditor(`Sửa ${field}`);
      fireEvent.change(screen.getByLabelText(field), { target: { value: "A original draft" } });
      fireEvent.click(screen.getByRole("button", { name: `Lưu ${field}` }));
    }
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(mutation).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("row", { name: /Case B/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-B"));
    fireEvent.click(screen.getByRole("row", { name: /Case A/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-A"));
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(3);
    await act(async () => resolveSave({ case_id: "case-A", row_version: 4 }));
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(3);
    expect(screen.getByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" })).toHaveTextContent("Plan case-A");
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledOnce();
  });

  it("does not let an older plan readback replace a newer outcome readback", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    let resolveOld!: (value: ReturnType<typeof buildCaseWorkspace>) => void;
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(buildCaseWorkspace())
      .mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }))
      .mockResolvedValueOnce(buildCaseWorkspace({ inspection: { ...buildCaseWorkspace().inspection, plan_row_version: 5, plan_decision_reference: "Newest plan", outcome_row_version: 7, outcome_result: "Newest outcome" } }));
    apiMocks.upsertInspectionPlan.mockResolvedValue({ case_id: "case-1", row_version: 4 });
    apiMocks.upsertInspectionOutcome.mockResolvedValue({ case_id: "case-1", row_version: 7 });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    await activateInlineEditor("Sửa Số/Tham chiếu QĐKT");
    fireEvent.change(screen.getByLabelText("Số/Tham chiếu QĐKT"), { target: { value: "Plan draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Số/Tham chiếu QĐKT" }));
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2));
    await activateInlineEditor("Sửa Kết quả kiểm tra");
    fireEvent.change(screen.getByLabelText("Kết quả kiểm tra"), { target: { value: "New outcome" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Đánh giá kết quả" }));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByRole("button", { name: "Sửa Kết quả kiểm tra" })).toHaveTextContent("Newest outcome"));
    await act(async () => resolveOld(buildCaseWorkspace({ inspection: { ...buildCaseWorkspace().inspection, plan_row_version: 4, plan_decision_reference: "Obsolete plan" } })));
    expect(screen.getByLabelText("Số/Tham chiếu QĐKT")).toHaveValue("Plan draft");
    expect(screen.queryByText("Obsolete plan")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lưu Số/Tham chiếu QĐKT" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Sửa Kết quả kiểm tra" })).toHaveTextContent("Newest outcome");
  });

  it("does not start readback from an unmounted Inspection command after a new SearchPage mounts", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    let resolveSave!: (value: Record<string, unknown>) => void;
    apiMocks.upsertInspectionPlan.mockImplementation(() => new Promise(resolve => { resolveSave = resolve; }));
    const old = renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    await flushSearchUrlSync();
    await activateInlineEditor("Sửa Số/Tham chiếu QĐKT");
    fireEvent.click(screen.getByRole("button", { name: "Lưu Số/Tham chiếu QĐKT" }));
    old.unmount();
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    await flushSearchUrlSync();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    await act(async () => resolveSave({ case_id: "case-1", row_version: 4 }));
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
  });

  it.each(["workspace", "approval-row"])("rejects a wrong-Case inspection readback (%s) without publishing it or upgrading the editor", async mismatch => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const wrong = buildCaseWorkspace(mismatch === "workspace"
      ? { case_summary: { ...buildCaseWorkspace().case_summary, id: "wrong-case" } }
      : { inspection: { ...buildCaseWorkspace().inspection, approval_submissions: [{ approval_submission_id: "wrong-approval", case_id: "wrong-case", stage: "PCT", round_no: 1 }] } });
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(buildCaseWorkspace()).mockResolvedValueOnce(wrong);
    apiMocks.upsertInspectionPlan.mockResolvedValue({ case_id: "case-1", row_version: 4 });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    await activateInlineEditor("Sửa Số/Tham chiếu QĐKT");
    fireEvent.change(screen.getByLabelText("Số/Tham chiếu QĐKT"), { target: { value: "Retained draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Số/Tham chiếu QĐKT" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("không khớp hồ sơ");
    expect(screen.getByLabelText("Số/Tham chiếu QĐKT")).toHaveValue("Retained draft");
    expect(apiMocks.upsertInspectionPlan).toHaveBeenCalledOnce();
  });

  it.each(["application", "assessment"] as const)("does not synthesize %s workspace confirmation when post-write GET fails", async section => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(buildCaseWorkspace()).mockRejectedValueOnce(new Error("Readback unavailable"));
    const mutation = section === "application" ? apiMocks.upsertCaseApplication : apiMocks.upsertCaseAssessment;
    mutation.mockResolvedValue({ case_id: "case-1", row_version: 99, decision_reference: "Server response", outcome_result: "Server response" });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    await screen.findByRole("button", { name: "Sửa Mã hồ sơ" });
    const edit = section === "application" ? "Sửa Mã hồ sơ" : "Sửa Kết quả thẩm định";
    const input = section === "application" ? "Mã hồ sơ" : "Kết quả thẩm định";
    await activateInlineEditor(edit);
    fireEvent.change(screen.getByLabelText(input), { target: { value: "Retained local draft" } });
    fireEvent.click(screen.getByRole("button", { name: section === "application" ? "Lưu Mã hồ sơ" : "Lưu Kết quả thẩm định" }));
    expect(await screen.findByText(/Máy chủ đã nhận thao tác nhưng không tải lại được workspace/)).toBeInTheDocument();
    expect(screen.getByLabelText(input)).toHaveValue("Retained local draft");
    const saveName = section === "application" ? "Lưu Mã hồ sơ" : "Lưu Kết quả thẩm định";
    expect(screen.getByRole("button", { name: saveName })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    expect(screen.getByLabelText(input)).toHaveValue("Retained local draft");
    expect(screen.getByRole("button", { name: saveName })).toBeDisabled();
    expect(mutation).toHaveBeenCalledOnce();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
  });

  it.each(["plan", "outcome"] as const)("does not synthesize %s workspace confirmation when post-write GET fails", async section => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(buildCaseWorkspace()).mockRejectedValueOnce(new Error("Readback unavailable"));
    const mutation = section === "plan" ? apiMocks.upsertInspectionPlan : apiMocks.upsertInspectionOutcome;
    mutation.mockResolvedValue({ case_id: "case-1", row_version: 99, decision_reference: "Server response", outcome_result: "Server response" });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    await screen.findByRole("button", { name: "Sửa Số/Tham chiếu QĐKT" });
    const edit = section === "plan" ? "Sửa Số/Tham chiếu QĐKT" : "Sửa Kết quả kiểm tra";
    const input = section === "plan" ? "Số/Tham chiếu QĐKT" : "Kết quả kiểm tra";
    await activateInlineEditor(edit);
    fireEvent.change(screen.getByLabelText(input), { target: { value: "Retained local draft" } });
    fireEvent.click(screen.getByRole("button", { name: section === "plan" ? "Lưu Số/Tham chiếu QĐKT" : "Lưu Đánh giá kết quả" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("không tải lại được workspace");
    expect(screen.getByLabelText(input)).toHaveValue("Retained local draft");
    expect(mutation).toHaveBeenCalledOnce();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
  });

  it.each(["create", "complete"] as const)("retains approval %s pending ownership through workflow tab remount", async action => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ inspection: { ...buildCaseWorkspace().inspection,
      approval_actions: [{ action_key: "create_approval_pct", available: true }, { action_key: "complete_approval:pct-remount", available: true, expected_version: 4 }],
      approval_submissions: [{ approval_submission_id: "pct-remount", case_id: "case-1", row_version: 4, stage: "PCT", round_no: 1, completed_on: null }],
    } }));
    let finish!: (value: unknown) => void;
    const mutate = action === "create" ? apiMocks.createInspectionApprovalSubmission : apiMocks.completeInspectionApprovalSubmission;
    mutate.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    renderApp(["/search"]);await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    if (action === "complete") fireEvent.change(screen.getByLabelText("Ngày hoàn tất trình"), { target: { value: "2026-11-01" } });
    fireEvent.click(screen.getByRole("button", { name: action === "create" ? "Tạo trình PCT" : "Hoàn tất PCT" }));
    fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(screen.getByRole("button", { name: "Tạo trình PCT" })).toBeDisabled();
    expect(mutate).toHaveBeenCalledOnce();
    await act(async () => finish({ approval_submission_id: "pct-remount", case_id: "case-1", row_version: 5 }));
  });

  it.each([
    { action: "create", failure: "readback" }, { action: "complete", failure: "readback" },
    { action: "create", failure: "network" }, { action: "complete", failure: "network" },
  ] as const)("requires canonical review before replaying approval $action after $failure ambiguity", async ({ action, failure }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const initial = buildCaseWorkspace({ inspection: { ...buildCaseWorkspace().inspection,
      approval_actions: [
        { action_key: "create_approval_pct", available: true, expected_version: null, label: "Tạo trình PCT", required_permissions: [] },
        { action_key: "complete_approval:pct-1", available: true, expected_version: 4, label: "Hoàn tất PCT", required_permissions: [] },
      ],
      approval_submissions: [{ approval_submission_id: "pct-1", case_id: "case-1", stage: "PCT", round_no: 1, row_version: 4, completed_on: null }],
    } });
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(initial).mockRejectedValue(Object.assign(new Error("Readback unavailable"), { status: 503 }));
    const mutate = action === "create" ? apiMocks.createInspectionApprovalSubmission : apiMocks.completeInspectionApprovalSubmission;
    if (failure === "network") mutate.mockRejectedValue(new TypeError("Response lost after send"));
    else mutate.mockResolvedValue({ approval_submission_id: "pct-1", case_id: "case-1", row_version: 5 });
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    const input = screen.getByLabelText(action === "create" ? "Tham chiếu trình" : "Ngày hoàn tất trình");
    fireEvent.change(input, { target: { value: action === "create" ? "Unverified intent" : "2026-11-01" } });
    const button = screen.getByRole("button", { name: action === "create" ? "Tạo trình PCT" : "Hoàn tất PCT" });
    fireEvent.click(button);
    await screen.findByRole("alert");
    expect(input).toHaveValue(action === "create" ? "Unverified intent" : "2026-11-01");
    expect(button).toBeDisabled();
    fireEvent.click(button);
    expect(mutate).toHaveBeenCalledOnce();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(failure === "readback" ? 2 : 1);
    fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    expect(screen.getByRole("button", { name: "Tạo trình PCT" })).toBeDisabled();
  });

  it("saves inspection plan with plan row_version, refreshes only selected case workspace, and preserves Kiểm tra context", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          inspection: {
            ...buildCaseWorkspace().inspection,
            plan_row_version: 3,
            plan_start_on: "2026-08-04",
            plan_end_on: "2026-08-05",
            planning_sheet_name: "KHKT-OLD",
          },
        }),
      )
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          inspection: {
            ...buildCaseWorkspace().inspection,
            plan_row_version: 4,
            plan_start_on: "2026-09-01",
            plan_end_on: "2026-09-02",
            planning_sheet_name: "KHKT-NEW",
            decision_document_hint: "QĐ-KT-NEW",
          },
        }),
      );
    apiMocks.upsertInspectionPlan.mockResolvedValue({
      case_id: "case-1",
      row_version: 4,
      plan_start_on: "2026-09-01",
      plan_end_on: "2026-09-02",
      planning_sheet_name: "KHKT-NEW",
      decision_document_hint: "QĐ-KT-NEW",
      audit_event_id: "audit-plan-1",
      inspection_event_id: "event-plan-1",
    });

    const { container } = renderApp(["/search?event_tab=Ki%E1%BB%83m+tra"]);

    expect(await screen.findByText("Kế hoạch kiểm tra")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Kiểm tra thực tế" })).toHaveAttribute("aria-current", "step");
    fireEvent.click(screen.getByText("Thông tin kế hoạch"));
    await activateInlineEditor("Sửa Từ ngày kế hoạch");
    fireEvent.change(screen.getByLabelText("Từ ngày kế hoạch"), { target: { value: "2026-09-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Từ ngày" }));

    await waitFor(() => {
      expect(apiMocks.upsertInspectionPlan).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.upsertInspectionPlan).toHaveBeenCalledWith(
      "case-1",
      {
        expected_version: 3,
        plan_start_on: "2026-09-01",
      },
      expect.objectContaining({
        username: "operator.local",
        role: "inspector",
      }),
      true,
      null,
    );
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("01-09-2026")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Kiểm tra thực tế" })).toHaveAttribute("aria-current", "step");
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it.each([
    ["canonical P2", buildSearchResult({ result_key: "site-1:GMP:canonical:line-p2", production_line_id: "line-uuid-2", production_line_code: "A", line_code: "A" }), "line-uuid-2", "A"],
    ["legacy-unlinked", buildSearchResult({ result_key: "site-1:GMP:legacy:A", production_line_id: null, production_line_code: "A", production_line_identity_state: "legacy_unlinked", line_code: "A" }), null, "A"],
    ["facility-wide", buildSearchResult({ result_key: "site-1:GMP:facility", production_line_id: null, production_line_code: null, production_line_identity_state: "facility_wide", line_code: null }), null, null],
  ])("saves case application for %s and preserves the selected workspace identity", async (_label, result, expectedProductionLineId, expectedLineCode) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [result], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace
      .mockResolvedValueOnce(buildWorkspace())
      .mockResolvedValueOnce(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace())
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          application: {
            ...buildCaseWorkspace().application,
            row_version: 5,
            submitted_on: "2026-08-31T00:00:00Z",
            dossier_code: "HS-2026-31",
            dossier_reference: "CV-31",
            applicant_name: "Công ty A",
          },
        }),
      );
    apiMocks.upsertCaseApplication.mockResolvedValue({
      case_id: "case-1",
      row_version: 5,
      submitted_on: "2026-08-31T00:00:00Z",
      dossier_code: "HS-2026-31",
      dossier_reference: "CV-31",
      applicant_name: "Công ty A",
      audit_event_id: "audit-application-1",
      inspection_event_id: "event-application-1",
    });

    const { container } = renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    await activateInlineEditor("Sửa Mã hồ sơ");
    expect(screen.queryByLabelText("Ngày nộp")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "HS-2026-31" } });
    fireEvent.keyDown(screen.getByLabelText("Mã hồ sơ"), { key: "Enter" });

    await waitFor(() => {
      expect(apiMocks.upsertCaseApplication).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.upsertCaseApplication).toHaveBeenCalledWith(
      "case-1",
      {
        expected_version: 4,
        dossier_code: "HS-2026-31",
      },
      expect.objectContaining({
        username: "operator.local",
        role: "inspector",
      }),
      true,
      null,
    );
    await waitFor(() => {
      expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe(expectedLineCode);
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe(expectedProductionLineId);
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("HS-2026-31")).toBeInTheDocument();
    expect(screen.getByText("31-08-2026")).toBeInTheDocument();
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("reconciles master state from canonical search after a verified Case close, without reload or duplicate transition", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: [buildSearchResult({ current_state: "awaiting_certificate_decision" })], total_count: 1, offset: 0, limit: 100 })
      .mockResolvedValue({ items: [buildSearchResult({ current_state: "closed" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const original = buildCaseWorkspace({
      transition_actions: [{
        action_key: "transition:closed", label: "Đã đóng hồ sơ", target_state: "closed",
        available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"],
      }],
    });
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(original)
      .mockResolvedValue({ ...original, case_summary: { ...original.case_summary, state: "closed", row_version: 9 }, transition_actions: [] });
    const { container } = renderApp(["/search?gxp_type=GMP"]);
    await screen.findByText("HS-001");
    const table = container.querySelector(".facility-table")!;
    const before = table.querySelector("tbody tr")?.textContent;
    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Đã đóng hồ sơ" }));
    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(table.querySelector("tbody tr")?.textContent).not.toBe(before));
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
    await flushSearchUrlSync();
  });

  it("reports canonical master refresh failure without inferring closed state or replaying Case transition", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: [buildSearchResult({ current_state: "awaiting_certificate_decision" })], total_count: 1, offset: 0, limit: 100 })
      .mockRejectedValueOnce(new Error("Canonical master unavailable"));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const original = buildCaseWorkspace({
      transition_actions: [{
        action_key: "transition:closed", label: "Đã đóng hồ sơ", target_state: "closed",
        available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"],
      }],
    });
    apiMocks.getCaseWorkspace.mockResolvedValueOnce(original).mockResolvedValue({
      ...original, case_summary: { ...original.case_summary, state: "closed", row_version: 9 }, transition_actions: [],
    });
    const { container } = renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Đã đóng hồ sơ" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Canonical master unavailable");
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
    expect(container.querySelector(".facility-table tbody tr")?.textContent ?? "").not.toContain("Đã đóng");
    await flushSearchUrlSync();
  });

  it("does not reconcile master after a definitive rejected Case transition", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const original = buildCaseWorkspace({
      transition_actions: [{
        action_key: "transition:rejected", label: "Rejected transition", target_state: "closed",
        available: true, expected_version: 8, reason_code: null, required_permissions: ["case.edit"],
      }],
    });
    apiMocks.getCaseWorkspace.mockResolvedValue(original);
    apiMocks.transitionCase.mockRejectedValue(buildApiError("Not permitted.", 403));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra thực tế" }));
    fireEvent.click(await screen.findByRole("button", { name: "Rejected transition" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not permitted.");
    expect(apiMocks.searchFacilities).toHaveBeenCalledOnce();
    expect(apiMocks.transitionCase).toHaveBeenCalledOnce();
    await flushSearchUrlSync();
  });

  it("refreshes the selected case and facility exactly once after a transition 409 without retrying", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    const transitionWorkspace = buildCaseWorkspace({
      transition_actions: [{
        action_key: "transition:certified",
        label: "Cấp chứng nhận",
        target_state: "certified",
        available: true,
        expected_version: 8,
        reason_code: null,
        required_permissions: ["case.edit"],
      }],
    });
    apiMocks.getFacilityWorkspace
      .mockResolvedValueOnce(buildWorkspace())
      .mockResolvedValueOnce(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(transitionWorkspace)
      .mockResolvedValueOnce(transitionWorkspace);
    apiMocks.transitionCase.mockRejectedValue(buildApiError("Stale case transition.", 409));

    const { container } = renderApp(["/search"]);

    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra thực tế" }));
    expect(await screen.findByRole("button", { name: "Cấp chứng nhận" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Cấp chứng nhận" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Stale case transition.");
    await waitFor(() => {
      expect(apiMocks.transitionCase).toHaveBeenCalledTimes(1);
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
      expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(container.querySelector(".facility-table tbody tr.selected")).not.toBeNull();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("keeps unsaved inspection outcome draft on 409 conflict and does not refetch master search", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.upsertInspectionOutcome.mockRejectedValue(
      buildApiError("Stale inspection_outcome update. Expected version 6, current version is 7.", 409),
    );

    renderApp(["/search?event_tab=Ki%E1%BB%83m+tra"]);

    expect(await screen.findByText("Thực hiện & kết quả")).toBeInTheDocument();
    await activateInlineEditor("Sửa Kết quả kiểm tra");
    fireEvent.change(screen.getByLabelText("Kết quả kiểm tra"), { target: { value: "Kết quả draft mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Đánh giá kết quả" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể lưu kết quả kiểm tra vì hồ sơ đã bị thay đổi hoặc đã ở trạng thái kết thúc. Tải lại workspace rồi thử lại.",
    );
    expect(screen.getByLabelText("Kết quả kiểm tra")).toHaveValue("Kết quả draft mới");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
  });

  it("saves canonical inspection periods with outcome row_version and refreshes facility history plus selected case only", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace
      .mockResolvedValueOnce(buildWorkspace())
      .mockResolvedValueOnce(
        buildWorkspace({
          history: [
            {
              ...buildWorkspace().history[0],
              occurred_on: "2026-09-04",
            },
            ...buildWorkspace().history.slice(1),
          ],
        }),
      );
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace())
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          inspection: {
            ...buildCaseWorkspace().inspection,
            outcome_row_version: 7,
            inspection_period_state: "KNOWN",
            inspection_period_segments: [{ id: "period-1", ordinal: 1, started_on: "2026-09-03", ended_on: "2026-09-04" }],
            outcome_decision_reference_compatibility: "QĐ-KT-UPDATED",
            bbkt_reference: "BBKT-UPDATED",
            outcome_result: "Đạt sau cập nhật",
          },
        }),
      );
    apiMocks.upsertInspectionPeriodSegments.mockResolvedValue({
      case_id: "case-1",
      row_version: 7,
      outcome_decision_reference_compatibility: "QĐ-KT-UPDATED",
      bbkt_reference: "BBKT-UPDATED",
      outcome_result: "Đạt sau cập nhật",
      audit_event_id: "audit-outcome-1",
      inspection_event_id: "event-outcome-1",
    });

    const { container } = renderApp(["/search?event_tab=Ki%E1%BB%83m+tra"]);

    expect(await screen.findByText("Thực hiện & kết quả")).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Sửa các đợt kiểm tra" })); });
    fireEvent.click(screen.getByRole("button", { name: "Thêm lần kiểm tra" }));
    fireEvent.change(screen.getByLabelText("Từ ngày lần 1"), { target: { value: "2026-09-03" } });
    fireEvent.change(screen.getByLabelText("Đến ngày lần 1"), { target: { value: "2026-09-04" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu các đợt kiểm tra" }));

    await waitFor(() => {
      expect(apiMocks.upsertInspectionPeriodSegments).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.upsertInspectionPeriodSegments).toHaveBeenCalledWith(
      "case-1",
      {
        expected_version: 6,
        segments: [{ ordinal: 1, started_on: "2026-09-03", ended_on: "2026-09-04" }],
      },
      expect.objectContaining({
        username: "operator.local",
        role: "inspector",
      }),
      true,
      null,
    );
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Đạt sau cập nhật")).toBeInTheDocument();
    expect(within(container.querySelector(".history-panel") as HTMLElement).getByText("04-09-2026")).toBeInTheDocument();
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });

  it("shows a clear Vietnamese conflict message and preserves unsaved values on stale case application save", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.upsertCaseApplication.mockRejectedValue(
      buildApiError("Stale case_application update. Expected version 4, current version is 5.", 409),
    );

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    await activateInlineEditor("Sửa Mã hồ sơ");
    fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "HS-CONFLICT" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể lưu vì hồ sơ đã bị thay đổi hoặc đã ở trạng thái kết thúc. Tải lại workspace rồi thử lại.",
    );
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("HS-CONFLICT");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
  });

  it("surfaces backend 403 and 422 validation errors clearly in the case application form", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.upsertCaseApplication
      .mockRejectedValueOnce(buildApiError("User is missing required permission: case.edit", 403))
      .mockRejectedValueOnce(buildApiError("Input should be a valid datetime", 422));

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    await activateInlineEditor("Sửa Mã hồ sơ");
    fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Bạn không có quyền cập nhật hồ sơ này.");

    fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Dữ liệu hồ sơ chưa hợp lệ.");
  });

  it("prevents double-submit while case application save is pending", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace
      .mockResolvedValueOnce(buildWorkspace())
      .mockResolvedValueOnce(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace())
      .mockResolvedValueOnce(buildCaseWorkspace());
    let releaseSave: () => void = () => {};
    apiMocks.upsertCaseApplication.mockImplementation(
      () =>
        new Promise((resolve) => {
          releaseSave = () =>
            resolve({
              case_id: "case-1",
              row_version: 5,
              submitted_on: "2026-01-15T00:00:00Z",
              dossier_code: "HS-001",
              dossier_reference: "QĐ-TN-01",
              applicant_name: "Nguyễn Văn A",
              audit_event_id: "audit-pending",
              inspection_event_id: null,
            });
        }),
    );

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    await activateInlineEditor("Sửa Mã hồ sơ");
    const submitButton = screen.getByRole("button", { name: "Lưu Mã hồ sơ" });
    fireEvent.click(submitButton);
    fireEvent.click(submitButton);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Lưu Mã hồ sơ" })).toBeDisabled();
    });
    expect(apiMocks.upsertCaseApplication).toHaveBeenCalledTimes(1);

    releaseSave();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Sửa Mã hồ sơ" })).toBeInTheDocument();
    });
  });

  it("saves case assessment with assessment row_version, keeps timeline read-only, and refreshes only selected case workspace", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace())
      .mockResolvedValueOnce(
        buildCaseWorkspace({
          processing: {
            ...buildCaseWorkspace().processing,
            row_version: 3,
            assessor_name: "Chuyên viên C",
          },
        }),
      );
    apiMocks.upsertCaseAssessment.mockResolvedValue({
      case_id: "case-1",
      row_version: 3,
      assessed_on: "2026-08-08T00:00:00Z",
      assessor_name: "Chuyên viên C",
      assessment_result: "Đề xuất cấp chứng nhận",
      notes: null,
      audit_event_id: "audit-assessment-1",
      inspection_event_id: null,
    });

    renderApp(["/search?event_tab=H%E1%BB%93+s%C6%A1"]);

    expect(await screen.findByRole("button", { name: "Sửa Người thẩm định" })).toBeInTheDocument();
    expect(screen.queryByText("Các mốc xử lý hành chính")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Ghi chú")).not.toBeInTheDocument();

    await activateInlineEditor("Sửa Người thẩm định");
    expect(screen.queryByLabelText("Ngày thẩm định")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Người thẩm định")).toHaveValue("Chuyên viên B");
    fireEvent.change(screen.getByLabelText("Người thẩm định"), { target: { value: "Chuyên viên C" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Người thẩm định" }));

    await waitFor(() => {
      expect(apiMocks.upsertCaseAssessment).toHaveBeenCalledTimes(1);
    });
    expect(apiMocks.upsertCaseAssessment).toHaveBeenCalledWith(
      "case-1",
      {
        expected_version: 2,
        assessor_name: "Chuyên viên C",
      },
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true,
      null,
    );
    await waitFor(() => {
      expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2);
    });
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Chuyên viên C")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    expect(screen.queryByRole("button", { name: "Sửa Người thẩm định" })).not.toBeInTheDocument();
    expect(screen.getByText("Tiếp nhận hồ sơ")).toBeInTheDocument();
    await flushSearchUrlSync();
  });

  it("places dossier assessment in registration and keeps timeline navigation independent of its mutation owner", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    const { container } = renderApp(["/search"]);
    await screen.findByRole("button", { name: "Sửa Người thẩm định" });
    expect(screen.getByRole("button", { name: "Sửa Kết quả thẩm định" })).toBeInTheDocument();
    expect(container.querySelectorAll(".registration-document-column > .document-workspace")).toHaveLength(1);
    expect(container.querySelectorAll(".registration-form-pane .case-assessment-section")).toHaveLength(1);
    fireEvent.click(screen.getByText("Thông tin bổ sung"));
    expect(container.querySelector(".case-application-additional")).toHaveAttribute("open");
    fireEvent.click(screen.getByText("Thông tin bổ sung"));
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();
    expect(apiMocks.upsertCaseApplication).not.toHaveBeenCalled();
    expect(screen.queryByText("Các mốc xử lý hành chính")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    expect(screen.getByText("Các mốc xử lý hành chính")).toBeInTheDocument();
    expect(container.querySelector(".processing-workflow-layout > .processing-timeline")).not.toBeNull();
    expect(container.querySelectorAll(".processing-document-column > .document-workspace")).toHaveLength(1);
    expect(container.querySelectorAll(".processing-workflow-layout .case-assessment-section")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Sửa Người thẩm định" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    expect(screen.getAllByRole("button", { name: "Sửa Người thẩm định" })).toHaveLength(1);
    expect(container.querySelectorAll('.history-table tr[aria-selected="true"]')).toHaveLength(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.upsertCaseAssessment).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });

  it.each([403, 404, 409])("keeps processing document identity, pending/error %s and navigation separate from mutations", async status => {
    const base = buildCaseWorkspace();
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(base);
    apiMocks.getDocumentDetail.mockResolvedValue({ document_id: "doc-cert-decision", family_code: "CERTIFICATE_DECISION", case_id: "case-1", title: "Processing document detail", variants: [{ id: "rendition-uuid", variant_type: "DOCX", language_code: "vi", is_active: true, versions: [{ id: "version-uuid", version_no: 4, original_filename: "same-name.docx", is_current: true, issued_on: null }] }], generation_runs: [] });
    let rejectOpen!: (error: Error) => void;
    apiMocks.openCaseDocumentCurrentContent.mockImplementation(() => new Promise((_, reject) => { rejectOpen = reject; }));
    const { container } = renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    expect(screen.queryByRole("button", { name: "Chọn Quyết định kiểm tra" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tạo Quyết định cấp CC" })).not.toBeInTheDocument();
    const select = screen.getByRole("button", { name: "Chọn Quyết định cấp CC" });
    fireEvent.focus(select);
    expect(apiMocks.getDocumentDetail).not.toHaveBeenCalled();
    fireEvent.click(select);
    await screen.findByText("version-uuid");
    expect(screen.getByText("rendition-uuid")).toBeInTheDocument();
    fireEvent.keyDown(select, { key: "F6" });
    expect(screen.getByRole("heading", { name: "Chi tiết tài liệu" })).toHaveFocus();
    fireEvent.click(screen.getByRole("tab", { name: "Phạm vi chứng nhận GPs" }));
    expect(screen.getByText("version-uuid")).toBeInTheDocument();
    const open = screen.getByRole("button", { name: "Mở Quyết định cấp CC" });
    fireEvent.click(open);
    expect(open).toBeDisabled();
    fireEvent.click(open);
    expect(apiMocks.openCaseDocumentCurrentContent).toHaveBeenCalledTimes(1);
    expect(apiMocks.openCaseDocumentCurrentContent.mock.calls[0].slice(0, 2)).toEqual(["case-1", "doc-cert-decision"]);
    await act(async () => rejectOpen(buildApiError("canonical document response", status)));
    expect(screen.getByRole("alert")).toHaveTextContent("canonical document response");
    expect(screen.getByText("version-uuid")).toBeInTheDocument();
    expect(select).toHaveAttribute("aria-pressed", "true");
    expect(open).toBeEnabled();
    expect(apiMocks.openCaseDocumentCurrentContent).toHaveBeenCalledTimes(1);
    expect(apiMocks.getDocumentDetail).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Hồ sơ đăng ký" }));
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    expect(container.querySelectorAll(".processing-document-column > .document-workspace")).toHaveLength(1);
    expect(container.querySelectorAll('.history-table tr[aria-selected="true"]')).toHaveLength(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.upsertCaseAssessment).not.toHaveBeenCalled();
    expect(apiMocks.upsertInspectionOutcome).not.toHaveBeenCalled();
    expect(apiMocks.prepareDocument).not.toHaveBeenCalled();
  });

  it("preserves unsaved case assessment value on 409 conflict and keeps the timeline read-only", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.upsertCaseAssessment.mockRejectedValue(
      buildApiError("Stale case_assessment update. Expected version 2, current version is 3.", 409),
    );

    renderApp(["/search?event_tab=H%E1%BB%93+s%C6%A1"]);

    expect(await screen.findByRole("button", { name: "Sửa Người thẩm định" })).toBeInTheDocument();
    await activateInlineEditor("Sửa Kết quả thẩm định");
    fireEvent.change(screen.getByLabelText("Kết quả thẩm định"), { target: { value: "Đề xuất trình ký" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Kết quả thẩm định" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể lưu vì bước xử lý đã bị thay đổi hoặc hồ sơ đã ở trạng thái kết thúc. Tải lại workspace rồi thử lại.",
    );
    expect(screen.getByLabelText("Kết quả thẩm định")).toHaveValue("Đề xuất trình ký");
    fireEvent.click(screen.getByRole("button", { name: "Xử lý tiếp" }));
    expect(screen.getByText("Tiếp nhận hồ sơ")).toBeInTheDocument();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    await flushSearchUrlSync();
  });

  it("shows only direct case-linked certificates inside event steps and does not fabricate site-wide business eligibility", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(
      buildCaseWorkspace({
        linked_gxp_certificates: [
          buildCaseWorkspace().linked_gxp_certificates[0],
          {
            ...buildCaseWorkspace().linked_gxp_certificates[0],
            certificate_id: "cert-a-old",
            latest_flag: false,
            certificate_number: "533/GCN-QLD",
            issue_date: "2021-09-14",
            expiry_date: "2027-09-14",
            status: "superseded",
            scope_summary: "Thuốc không vô trùng cũ",
          },
        ],
        linked_business_eligibility_certificates: [],
      }),
    );

    renderApp(["/search"]);

    expect(await screen.findByText("HS-001")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /Cấp chứng nhận GPs/ }));
    expect(await screen.findByRole("heading", { name: "Chứng nhận GxP liên kết" })).toBeInTheDocument();
    expect(document.querySelector(".case-gxp-workflow-layout .case-gxp-certificate-pane .event-linked-certificate-workspace")).not.toBeNull();
    expect(document.querySelectorAll(".case-gxp-document-column > .document-workspace")).toHaveLength(1);
    expect(screen.getAllByText("195/GCN-QLD").length).toBeGreaterThan(0);
    expect(screen.getAllByText("533/GCN-QLD").length).toBeGreaterThan(0);
    expect(screen.queryByText("ADMIN-001")).not.toBeInTheDocument();
    expect(screen.queryByText("B-001")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cấp chứng nhận ĐĐK" }));
    expect(await screen.findByText("Chưa có chứng nhận ĐĐK liên kết")).toBeInTheDocument();
    expect(screen.queryByText("1201/ĐKKDD-BYT")).not.toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
  });

  it("selects case-linked certificate UUIDs independently of focus, duplicate numbers and latest flags", async () => {
    const a = buildCaseWorkspace().linked_gxp_certificates[0];
    const b = { ...a, certificate_id: "certificate-B", certificate_number: a.certificate_number, latest_flag: false, scope_summary: "Only B certificate scope", row_version: 9 };
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ linked_gxp_certificates: [a, b] }));
    renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(screen.getByRole("button", { name: "Cấp chứng nhận GPs" }));
    const rows = within(screen.getByRole("table", { name: "Chứng nhận GxP liên kết" })).getAllByRole("row").slice(1);
    act(() => rows[0].focus());
    fireEvent.keyDown(rows[0], { key: "ArrowDown" });
    expect(rows[1]).toHaveFocus();
    expect(rows[0]).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByText("Only B certificate scope")).not.toBeInTheDocument();
    fireEvent.keyDown(rows[1], { key: "Enter" });
    expect(rows[1]).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Only B certificate scope")).toBeInTheDocument();
    expect(Array.from(document.querySelectorAll('.case-gxp-certificate-pane .legacy-certificate-heading .detail-label'), node => node.textContent)).toEqual(["Mã số Chứng chỉ", "Ngày cấp", "Ngày hết hạn", "Tiêu chuẩn"]);
    expect(apiMocks.getGxpCertificateDetail).not.toHaveBeenCalled();
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.issueGxpCertificate).not.toHaveBeenCalled();
    expect(apiMocks.promoteGxpCertificateCurrent).not.toHaveBeenCalled();
    await flushSearchUrlSync();
  });

  it("keeps dashboard drilldown links aligned with the accepted facility-level semantics", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));

    renderApp(["/"]);

    await screen.findByText("Bảng điều phối nghiệp vụ");

    expect(screen.getByText("Cơ sở có hồ sơ đang xử lý")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở chờ kiểm tra")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở chờ cấp chứng nhận")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở có GCN còn hiệu lực")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở có GCN sắp hết hạn 90 ngày")).toBeInTheDocument();
    expect(screen.getByText("Cơ sở có thay đổi chưa hoàn tất")).toBeInTheDocument();
  });

  it("renders the GxP certificate workspace as list plus detail and keeps search results untouched when switching certificates", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);
    apiMocks.listSiteGxpCertificates.mockResolvedValue({
      items: [
        {
          certificate_id: "cert-a-new",
          site_id: "site-1",
          case_id: "case-1",
          certificate_type: "GMP",
          line_code: "A",
          context_match_kind: "exact_line",
          latest_flag: true,
          certificate_number: "195/GCN-QLD",
          issue_date: "2025-04-17",
          expiry_date: "2027-04-17",
          applicable_standard: "WHO-GMP",
          issuing_authority: "Cục Quản lý Dược Việt Nam",
          status: "active",
        },
        {
          certificate_id: "cert-a-old",
          site_id: "site-1",
          case_id: "case-1",
          certificate_type: "GMP",
          line_code: "A",
          context_match_kind: "exact_line",
          latest_flag: false,
          certificate_number: "533/GCN-QLD",
          issue_date: "2021-09-14",
          expiry_date: "2027-09-14",
          applicable_standard: "WHO-GMP",
          issuing_authority: "Cục Quản lý Dược Việt Nam",
          status: "superseded",
        },
      ],
    });
    apiMocks.getGxpCertificateDetail
      .mockResolvedValueOnce({
        certificate_id: "cert-a-new",
        row_version: 3,
        site_id: "site-1",
        case_id: "case-1",
        certificate_type: "GMP",
        line_code: "A",
        issuance_basis: "inspection_case",
        latest_flag: true,
        certificate_number: "195/GCN-QLD",
        issue_date: "2025-04-17",
        expiry_date: "2027-04-17",
        applicable_standard: "WHO-GMP",
        issuing_authority: "Cục Quản lý Dược Việt Nam",
        status: "active",
        facility_name: "Nhà máy A",
        address: "KCN A",
        company_name: "Công ty A",
        company_legal_address: "123 Trụ sở chính",
        scope_summary: "Thuốc không vô trùng",
        limitation_text: null,
        source_description: "Đợt kiểm tra GMP ngày 10-01-2025",
        action_readiness: [
          {
            action_key: "promote_current",
            label: "Đặt làm chứng nhận hiện hành",
            available: true,
            reason_code: null,
            required_permissions: ["certificate.approve"],
            expected_version: 3,
          },
        ],
      })
      .mockResolvedValueOnce({
        certificate_id: "cert-a-old",
        site_id: "site-1",
        case_id: "case-1",
        certificate_type: "GMP",
        line_code: "A",
        issuance_basis: "inspection_case",
        latest_flag: false,
        certificate_number: "533/GCN-QLD",
        issue_date: "2021-09-14",
        expiry_date: "2027-09-14",
        applicable_standard: "WHO-GMP",
        issuing_authority: "Cục Quản lý Dược Việt Nam",
        status: "superseded",
        facility_name: "Nhà máy A",
        address: "KCN A",
        company_name: "Công ty A",
        company_legal_address: "123 Trụ sở chính",
        scope_summary: "Thuốc không vô trùng cũ",
        limitation_text: null,
        source_description: "Đợt kiểm tra GMP ngày 14-09-2021",
      });

    renderApp(["/search?facility_tab=Gi%E1%BA%A5y%20ch%E1%BB%A9ng%20nh%E1%BA%ADn%20GxP"]);

    expect(await screen.findByRole("heading", { name: "Danh mục GCN GxP" })).toBeInTheDocument();
    expect(document.querySelector(".certificate-workspace-split.master-detail-split.master-detail-split-certificate")).not.toBeNull();
    expect(document.querySelector(".certificate-list-panel.master-list-pane")).not.toBeNull();
    expect(document.querySelector(".certificate-detail-panel.detail-pane")).not.toBeNull();
    const gxpCertificateTable = document.querySelector(".certificate-history-table");
    expect(within(gxpCertificateTable as HTMLElement).queryByRole("columnheader", { name: "GxP" })).not.toBeInTheDocument();
    expect(within(gxpCertificateTable as HTMLElement).getByRole("columnheader", { name: "DC" })).toBeInTheDocument();
    expect(within(gxpCertificateTable as HTMLElement).getByText("195/GCN-QLD")).toBeInTheDocument();
    expect(screen.getByText("533/GCN-QLD")).toBeInTheDocument();
    expect(await screen.findByText("Thuốc không vô trùng")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Đặt làm chứng nhận hiện hành" })).toBeEnabled();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByText("533/GCN-QLD"));

    await waitFor(() => {
      expect(apiMocks.getGxpCertificateDetail).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText("Thuốc không vô trùng cũ")).toBeInTheDocument();
    expect(screen.getByText("Đã được thay thế")).toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.listSiteGxpCertificates).toHaveBeenCalledTimes(1);
  });

  it("continues from issued Case to its exact non-current Certificate UUID without promoting", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    const certificateIssueReadiness = {
      action_key: "issue_certificate",
      label: "Cấp chứng nhận GxP",
      available: true,
      reason_code: null,
      required_permissions: ["certificate.issue"],
      certificate_type: "GMP",
      issuance_basis: "inspection_case",
    };
    apiMocks.getCaseWorkspace
      .mockResolvedValueOnce(buildCaseWorkspace({ certificate_issue_readiness: certificateIssueReadiness }))
      .mockResolvedValueOnce(buildCaseWorkspace({ certificate_issue_readiness: { ...certificateIssueReadiness, available: false, reason_code: "certificate_already_issued" } }));
    const candidate = {
      certificate_id: "cert-new", site_id: "site-1", case_id: "case-1",
      certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1",
      context_match_kind: "exact_line", latest_flag: false, certificate_number: "GCN-NEW",
      issue_date: null, expiry_date: null, applicable_standard: "WHO-GMP",
      issuing_authority: null, status: "superseded",
    };
    const existing = { ...candidate, certificate_id: "cert-existing", certificate_number: "GCN-OLD", latest_flag: true };
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [existing, candidate] });
    apiMocks.getGxpCertificateDetail.mockResolvedValue({
      ...candidate, row_version: 1, issuance_basis: "inspection_case", facility_name: "Nhà máy A",
      company_name: "Công ty A", scope_summary: null, scopes: [], action_readiness: [{
        action_key: "promote_current", label: "Đặt làm chứng nhận hiện hành", available: true,
        reason_code: null, expected_version: 1, required_permissions: ["certificate.issue"],
      }],
    });
    apiMocks.issueGxpCertificate.mockResolvedValue({ certificate_id: "cert-new", row_version: 1, latest_flag: false });

    renderApp(["/search"]);
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GPs" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cấp chứng nhận GxP" }));
    const dialog = screen.getByRole("dialog", { name: "Cấp giấy chứng nhận GxP" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Số GCN" }), { target: { value: "GCN-NEW" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cấp giấy chứng nhận" }));

    await waitFor(() => expect(apiMocks.issueGxpCertificate).toHaveBeenCalledWith(
      "site-1",
      expect.objectContaining({
        case_id: "case-1", certificate_type: "GMP", issuance_basis: "inspection_case",
        certificate_number: "GCN-NEW", scopes: [],
      }),
      expect.objectContaining({ username: "operator.local", role: "inspector" }),
      true, null,
    ));
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("table", { name: "Danh mục GCN GxP" })).toBeInTheDocument();
    expect(await screen.findByText(/Chứng nhận này chưa là chứng nhận hiện hành/)).toBeInTheDocument();
    const list = screen.getByRole("table", { name: "Danh mục GCN GxP" });
    expect(within(list).getByText("GCN-NEW").closest("tr")).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.listSiteGxpCertificates).toHaveBeenCalledTimes(1);
    expect(apiMocks.getGxpCertificateDetail).toHaveBeenCalledExactlyOnceWith("cert-new", expect.anything(), true, null);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.promoteGxpCertificateCurrent).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Đặt làm chứng nhận hiện hành" })).toBeEnabled();
    await flushSearchUrlSync();
  });

  it("refreshes the canonical master after verified GxP promotion without losing selection or replaying the write", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: [buildSearchResult({ certificate_scope_summary: "Phạm vi chứng nhận cũ" })], total_count: 1, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: [buildSearchResult({ certificate_scope_summary: "Phạm vi chứng nhận mới" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const candidate = {
      certificate_id: "cert-promote", site_id: "site-1", case_id: "case-1",
      certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1",
      context_match_kind: "exact_line", latest_flag: false,
      certificate_number: "GCN-NEW", issue_date: "2026-10-01",
      expiry_date: "2029-10-01", applicable_standard: "WHO-GMP",
      issuing_authority: "Cục Quản lý Dược Việt Nam", status: "superseded",
    };
    apiMocks.listSiteGxpCertificates
      .mockResolvedValueOnce({ items: [candidate] })
      .mockResolvedValueOnce({ items: [{ ...candidate, latest_flag: true, status: "active" }] });
    apiMocks.getGxpCertificateDetail
      .mockResolvedValueOnce({
        ...candidate, row_version: 3, facility_name: "Nhà máy A", scopes: [],
        action_readiness: [{ action_key: "promote_current", label: "Đặt làm chứng nhận hiện hành",
          available: true, expected_version: 3, required_permissions: ["certificate.approve"] }],
      })
      .mockResolvedValueOnce({ ...candidate, row_version: 4, latest_flag: true, status: "active", scopes: [], action_readiness: [] });
    apiMocks.promoteGxpCertificateCurrent.mockResolvedValue(null);

    const { container } = renderApp(["/search?facility_tab=Gi%E1%BA%A5y%20ch%E1%BB%A9ng%20nh%E1%BA%ADn%20GxP"]);
    await screen.findByRole("button", { name: "Đặt làm chứng nhận hiện hành" });
    const master = container.querySelector(".facility-table")!;
    expect(master.querySelector("tbody tr")?.textContent).toContain("Phạm vi chứng nhận cũ");
    fireEvent.click(screen.getByRole("button", { name: "Đặt làm chứng nhận hiện hành" }));

    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(master.querySelector("tbody tr")?.textContent).toContain("Phạm vi chứng nhận mới"));
    expect(master.querySelector("tbody tr.selected")).not.toBeNull();
    expect(apiMocks.promoteGxpCertificateCurrent).toHaveBeenCalledOnce();
    expect(apiMocks.getGxpCertificateDetail).toHaveBeenCalledTimes(2);
    await flushSearchUrlSync();
  });

  it.each([
    { kind: "wrong Certificate UUID", readbackId: "cert-other", readbackCurrent: true },
    { kind: "not yet current", readbackId: "cert-pending", readbackCurrent: false },
  ])("does not reconcile master after a GxP promotion with $kind in canonical readback", async ({ readbackId, readbackCurrent }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({
      items: [buildSearchResult({ certificate_scope_summary: "Master before promotion" })],
      total_count: 1, offset: 0, limit: 100,
    });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const candidate = {
      certificate_id: "cert-pending", site_id: "site-1", case_id: "case-1",
      certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1",
      production_line_identity_state: "canonical", context_match_kind: "exact_line",
      latest_flag: false, certificate_number: "GCN-NEW", issue_date: null, expiry_date: null,
      applicable_standard: "WHO-GMP", issuing_authority: null, status: "superseded",
    };
    apiMocks.listSiteGxpCertificates
      .mockResolvedValueOnce({ items: [candidate] })
      .mockResolvedValueOnce({ items: [{ ...candidate, latest_flag: readbackCurrent }] });
    apiMocks.getGxpCertificateDetail
      .mockResolvedValueOnce({
        ...candidate, row_version: 3, facility_name: "Nhà máy A", scopes: [],
        action_readiness: [{
          action_key: "promote_current", label: "Đặt làm chứng nhận hiện hành",
          available: true, expected_version: 3, required_permissions: ["certificate.approve"],
        }],
      })
      .mockResolvedValueOnce({
        ...candidate, certificate_id: readbackId, row_version: 4,
        latest_flag: readbackCurrent, scopes: [], action_readiness: [],
      });
    apiMocks.promoteGxpCertificateCurrent.mockResolvedValue(null);
    const { container } = renderApp(["/search?facility_tab=Gi%E1%BA%A5y%20ch%E1%BB%A9ng%20nh%E1%BA%ADn%20GxP"]);
    fireEvent.click(await screen.findByRole("button", { name: "Đặt làm chứng nhận hiện hành" }));
    await waitFor(() => expect(apiMocks.getGxpCertificateDetail).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.listSiteGxpCertificates).toHaveBeenCalledTimes(2));
    // Let the rejected canonical verification propagate through the mutation owner.
    await flushSearchUrlSync();
    expect(apiMocks.promoteGxpCertificateCurrent).toHaveBeenCalledOnce();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(container.querySelector(".facility-table tbody tr")?.textContent).toContain("Master before promotion");
    await flushSearchUrlSync();
  });

  it.each([
    { kind: "GxP", tab: "Giấy chứng nhận GxP", list: "listSiteGxpCertificates", load: "getGxpCertificateDetail", id: "certificate_id", table: "Danh mục GCN GxP" },
    { kind: "ĐĐK", tab: "Giấy chứng nhận đủ điều kiện", list: "listSiteBusinessEligibilityCertificates", load: "getBusinessEligibilityDetail", id: "business_eligibility_certificate_id", table: "Danh mục GCN đủ điều kiện" },
  ] as const)("$kind keeps focus separate from requests and rejects a late A detail after B selection", async ({ tab, list, load, id, table }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const item = { site_id: "site-1", certificate_number: "SAME-REFERENCE", certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1", context_match_kind: "exact_line", latest_flag: false, issue_date: null, issued_on: null, expiry_date: null, issuance_sequence_text: "1" };
    apiMocks[list].mockResolvedValue({ items: [{ ...item, [id]: "certificate-A" }, { ...item, [id]: "certificate-B" }], issue_readiness: null });
    let resolveA!: (value: unknown) => void;
    let resolveB!: (value: unknown) => void;
    apiMocks[load].mockImplementationOnce(() => new Promise(resolve => { resolveA = resolve; })).mockImplementationOnce(() => new Promise(resolve => { resolveB = resolve; }));
    renderApp([`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`]);
    const rows = within(await screen.findByRole("table", { name: table })).getAllByRole("row").slice(1);
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(1));
    act(() => rows[0].focus());
    for (const key of ["ArrowDown", "Home", "End", "ArrowUp", "ArrowDown"]) fireEvent.keyDown(document.activeElement!, { key });
    expect(rows[1]).toHaveFocus();
    expect(rows[0]).toHaveAttribute("aria-selected", "true");
    expect(apiMocks[load]).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(rows[1], { key: "Enter" });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(2));
    expect(apiMocks[load].mock.calls.map(call => call[0])).toEqual(["certificate-A", "certificate-B"]);
    expect(screen.getByText(/Đang tải chi tiết/)).toBeInTheDocument();
    const detail = { ...item, [id]: "certificate-B", row_version: 3, facility_name: "B authoritative detail", linked_gxp_certificates: [], scopes: [], action_readiness: [] };
    await act(async () => resolveB(detail));
    expect(await screen.findByText("B authoritative detail")).toBeInTheDocument();
    await act(async () => resolveA({ ...detail, [id]: "certificate-A", facility_name: "A stale detail" }));
    expect(screen.queryByText("A stale detail")).not.toBeInTheDocument();
    expect(rows[1]).toHaveFocus();
    fireEvent.keyDown(rows[1], { key: " " });
    fireEvent.click(rows[1]);
    expect(apiMocks[load]).toHaveBeenCalledTimes(2);
    expect(apiMocks[list]).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
  });

  it.each([
    { kind: "GxP", tab: "Giấy chứng nhận GxP", list: "listSiteGxpCertificates", load: "getGxpCertificateDetail", id: "certificate_id", table: "Danh mục GCN GxP", selectedKey: "selectedGxpId", detailKey: "gxpDetailId" },
    { kind: "ĐĐK", tab: "Giấy chứng nhận đủ điều kiện", list: "listSiteBusinessEligibilityCertificates", load: "getBusinessEligibilityDetail", id: "business_eligibility_certificate_id", table: "Danh mục GCN đủ điều kiện", selectedKey: "selectedEligibilityId", detailKey: "eligibilityDetailId" },
  ] as const)("access-bound certificate ownership: $kind excludes A detail from B's first committed render", async ({ tab, list, load, id, table, selectedKey, detailKey }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const item = { site_id: "site-1", certificate_number: "SAME-REFERENCE", certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1", context_match_kind: "exact_line", latest_flag: false, issue_date: null, issued_on: null, expiry_date: null, issuance_sequence_text: "1" };
    apiMocks[list].mockResolvedValue({ items: [{ ...item, [id]: "certificate-A" }, { ...item, [id]: "certificate-B" }], issue_readiness: null });
    apiMocks[load].mockImplementation((certificateId: string) => Promise.resolve({
      ...item, [id]: certificateId, row_version: 3, facility_name: `${certificateId} detail`, linked_gxp_certificates: [], scopes: [], action_readiness: [],
    }));

    renderApp([`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`]);
    await screen.findByText("certificate-A detail");
    const commits: Array<Record<string, unknown>> = [];
    certificateWorkspaceCommit.observe.mockImplementation((snapshot) => {
      if (snapshot[selectedKey] === "certificate-B") commits.push(snapshot);
    });
    fireEvent.click(within(screen.getByRole("table", { name: table })).getAllByRole("row")[2]);
    await screen.findByText("certificate-B detail");

    expect(commits.length).toBeGreaterThan(0);
    expect(commits.every((snapshot) => snapshot[detailKey] !== "certificate-A")).toBe(true);
  });

  it.each([
    { kind: "GxP", tab: "Giấy chứng nhận GxP", list: "listSiteGxpCertificates", load: "getGxpCertificateDetail", id: "certificate_id", facilityKey: "gxpDetailFacility" },
    { kind: "ĐĐK", tab: "Giấy chứng nhận đủ điều kiện", list: "listSiteBusinessEligibilityCertificates", load: "getBusinessEligibilityDetail", id: "business_eligibility_certificate_id", facilityKey: "eligibilityDetailFacility" },
  ] as const)("access-bound certificate ownership: $kind binds same-UUID detail and readiness to the active access generation", async ({ tab, list, load, id, facilityKey }) => {
    const item = { site_id: "site-1", certificate_number: "SHARED-ID", certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1", context_match_kind: "exact_line", latest_flag: true, issue_date: null, issued_on: null, expiry_date: null, issuance_sequence_text: "1" };
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    apiMocks[list]
      .mockResolvedValueOnce({ items: [{ ...item, [id]: "shared-certificate" }], issue_readiness: id === "business_eligibility_certificate_id" ? { action_key: "issue_business_eligibility", label: "A readiness", available: true, reason_code: null, required_permissions: [] } : null })
      .mockResolvedValueOnce({ items: [{ ...item, [id]: "shared-certificate" }], issue_readiness: id === "business_eligibility_certificate_id" ? { action_key: "issue_business_eligibility", label: "B readiness", available: false, reason_code: "B-only", required_permissions: [] } : null });
    let resolveB!: (value: unknown) => void;
    apiMocks[load]
      .mockResolvedValueOnce({ ...item, [id]: "shared-certificate", row_version: 1, facility_name: "Access A detail", linked_gxp_certificates: [], scopes: [], action_readiness: [] })
      .mockImplementationOnce(() => new Promise((resolve) => { resolveB = resolve; }));

    const { credentialCallback } = await renderOidcSearch(`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`);
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await screen.findByText("Access A detail");
    const commits: Array<Record<string, unknown>> = [];
    certificateWorkspaceCommit.observe.mockImplementation((snapshot) => { commits.push(snapshot); });

    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(2));
    expect(commits.every((snapshot) => snapshot[facilityKey] !== "Access A detail")).toBe(true);
    if (id === "business_eligibility_certificate_id") {
      expect(commits.every((snapshot) => snapshot.eligibilityIssueLabel !== "A readiness")).toBe(true);
    }
    await act(async () => resolveB({ ...item, [id]: "shared-certificate", row_version: 2, facility_name: "Access B detail", linked_gxp_certificates: [], scopes: [], action_readiness: [] }));
    expect(await screen.findByText("Access B detail")).toBeInTheDocument();
    expect(apiMocks[list]).toHaveBeenCalledTimes(2);
    expect(apiMocks[load]).toHaveBeenCalledTimes(2);
  });

  it.each([
    { kind: "GxP", tab: "Giấy chứng nhận GxP", list: "listSiteGxpCertificates", load: "getGxpCertificateDetail", id: "certificate_id", staleStatus: 403 },
    { kind: "ĐĐK", tab: "Giấy chứng nhận đủ điều kiện", list: "listSiteBusinessEligibilityCertificates", load: "getBusinessEligibilityDetail", id: "business_eligibility_certificate_id", staleStatus: 409 },
  ] as const)("access-bound certificate ownership: $kind rejects reversed A-B-A detail success and HTTP $staleStatus", async ({ tab, list, load, id, staleStatus }) => {
    const item = { site_id: "site-1", certificate_number: "SHARED-ID", certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1", context_match_kind: "exact_line", latest_flag: true, issue_date: null, issued_on: null, expiry_date: null, issuance_sequence_text: "1" };
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    apiMocks[list].mockResolvedValue({ items: [{ ...item, [id]: "shared-certificate" }], issue_readiness: null });
    const pending = Array.from({ length: 3 }, () => {
      let resolve!: (value: unknown) => void;
      let reject!: (reason: unknown) => void;
      const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
      return { promise, resolve, reject };
    });
    apiMocks[load]
      .mockImplementationOnce(() => pending[0].promise)
      .mockImplementationOnce(() => pending[1].promise)
      .mockImplementationOnce(() => pending[2].promise);

    const { credentialCallback } = await renderOidcSearch(`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`);
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(1));
    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(2));
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(3));

    await act(async () => pending[2].resolve({ ...item, [id]: "shared-certificate", row_version: 3, facility_name: "Current A generation", linked_gxp_certificates: [], scopes: [], action_readiness: [] }));
    expect(await screen.findByText("Current A generation")).toBeInTheDocument();
    await act(async () => {
      pending[1].resolve({ ...item, [id]: "shared-certificate", row_version: 2, facility_name: "Stale B generation", linked_gxp_certificates: [], scopes: [], action_readiness: [] });
      pending[0].reject(buildApiError("Stale first A failure", staleStatus));
    });

    expect(screen.getByText("Current A generation")).toBeInTheDocument();
    expect(screen.queryByText("Stale B generation")).not.toBeInTheDocument();
    expect(screen.queryByText("Stale first A failure")).not.toBeInTheDocument();
    expect(apiMocks[list]).toHaveBeenCalledTimes(3);
    expect(apiMocks[load]).toHaveBeenCalledTimes(3);
  });

  it.each([
    { kind: "GxP", tab: "Giấy chứng nhận GxP", list: "listSiteGxpCertificates", load: "getGxpCertificateDetail", id: "certificate_id" },
    { kind: "ĐĐK", tab: "Giấy chứng nhận đủ điều kiện", list: "listSiteBusinessEligibilityCertificates", load: "getBusinessEligibilityDetail", id: "business_eligibility_certificate_id" },
  ] as const)("access-bound certificate ownership: $kind drops a pending detail on logout before a new access owner loads", async ({ tab, list, load, id }) => {
    const item = { site_id: "site-1", certificate_number: "SHARED-ID", certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1", context_match_kind: "exact_line", latest_flag: true, issue_date: null, issued_on: null, expiry_date: null, issuance_sequence_text: "1" };
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    apiMocks[list].mockResolvedValue({ items: [{ ...item, [id]: "shared-certificate" }], issue_readiness: null });
    let resolveOld!: (value: unknown) => void;
    apiMocks[load]
      .mockImplementationOnce(() => new Promise((resolve) => { resolveOld = resolve; }))
      .mockResolvedValueOnce({ ...item, [id]: "shared-certificate", row_version: 2, facility_name: "New owner detail", linked_gxp_certificates: [], scopes: [], action_readiness: [] });

    const { credentialCallback } = await renderOidcSearch(`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`);
    await act(async () => { credentialCallback({ credential: "synthetic-A" }); });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(1));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Đăng xuất" })); });
    expect(await screen.findByText("Cần đăng nhập")).toBeInTheDocument();
    await act(async () => resolveOld({ ...item, [id]: "shared-certificate", row_version: 1, facility_name: "Logged-out stale detail", linked_gxp_certificates: [], scopes: [], action_readiness: [] }));
    expect(screen.queryByText("Logged-out stale detail")).not.toBeInTheDocument();

    await act(async () => { credentialCallback({ credential: "synthetic-B" }); });
    expect(await screen.findByText("New owner detail")).toBeInTheDocument();
    expect(screen.queryByText("Logged-out stale detail")).not.toBeInTheDocument();
    expect(apiMocks[list]).toHaveBeenCalledTimes(2);
    expect(apiMocks[load]).toHaveBeenCalledTimes(2);
  });

  it.each([
    { tab: "Giấy chứng nhận GxP", list: "listSiteGxpCertificates", load: "getGxpCertificateDetail", id: "certificate_id", table: "Danh mục GCN GxP" },
    { tab: "Giấy chứng nhận đủ điều kiện", list: "listSiteBusinessEligibilityCertificates", load: "getBusinessEligibilityDetail", id: "business_eligibility_certificate_id", table: "Danh mục GCN đủ điều kiện" },
  ] as const)("$tab clears A-owned error in B's first commit and shows B's own failure", async ({ tab, list, load, id, table }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    apiMocks[list].mockResolvedValue({ items: [{ [id]: "certificate-A", site_id: "site-1", certificate_type: "GMP" }, { [id]: "certificate-B", site_id: "site-1", certificate_type: "GMP" }], issue_readiness: null });
    let rejectB!: (error: Error) => void;
    apiMocks[load].mockRejectedValueOnce(new Error("Error owned by certificate A")).mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectB = reject; }));
    renderApp([`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`]);
    await screen.findByRole("table", { name: table });
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(1));
    await screen.findByText("Error owned by certificate A");
    const snapshots: boolean[] = [];
    contextCommit.observe.mockImplementation(() => {
      const rows = screen.queryByRole("table", { name: table })?.querySelectorAll("tbody tr");
      if (rows?.[1]?.getAttribute("aria-selected") === "true") snapshots.push(Boolean(screen.queryByText("Error owned by certificate A")));
    });
    fireEvent.click(within(screen.getByRole("table", { name: table })).getAllByRole("row")[2]);
    await waitFor(() => expect(apiMocks[load]).toHaveBeenCalledTimes(2));
    expect(snapshots.length).toBeGreaterThan(0);
    expect(snapshots.every(value => !value)).toBe(true);
    expect(screen.getByText(/Đang tải chi tiết/)).toBeInTheDocument();
    await act(async () => rejectB(new Error("B own failure")));
    expect(await screen.findByRole("alert")).toHaveTextContent("B own failure");
    expect(apiMocks[load]).toHaveBeenCalledTimes(2);
  });

  it.each([
    { kind: "gxp", action: "edit" }, { kind: "ddk", action: "edit" },
    { kind: "gxp", action: "promote" }, { kind: "ddk", action: "promote" },
  ] as const)("ignores $kind $action readback from the previous A-B-A selection generation", async ({ kind, action }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const gxp = kind === "gxp";
    const idKey = gxp ? "certificate_id" : "business_eligibility_certificate_id";
    const tab = gxp ? "Giấy chứng nhận GxP" : "Giấy chứng nhận đủ điều kiện";
    const editLabel = gxp ? "Cập nhật chứng nhận" : "Cập nhật GCN đủ điều kiện";
    const table = gxp ? "Danh mục GCN GxP" : "Danh mục GCN đủ điều kiện";
    const base = { site_id: "site-1", company_id: "company-1", case_id: "case-1", certificate_type: "GMP", line_code: "A", production_line_id: "line-uuid-1", context_match_kind: "exact_line", latest_flag: true, certificate_number: "SAME", issue_date: null, issued_on: null, expiry_date: null, issuance_sequence_text: "1", scopes: [], linked_gxp_certificates: [],
      row_version: 7, action_readiness: [
        { action_key: "edit_latest_version", label: editLabel, available: true, expected_version: 7, required_permissions: ["certificate.edit"], reason_code: null },
        { action_key: "promote_current", label: "Đặt hiện hành", available: true, expected_version: 7, required_permissions: ["certificate.approve"], reason_code: null },
      ] };
    const list = gxp ? apiMocks.listSiteGxpCertificates : apiMocks.listSiteBusinessEligibilityCertificates;
    const load = gxp ? apiMocks.getGxpCertificateDetail : apiMocks.getBusinessEligibilityDetail;
    const mutate = action === "promote"
      ? gxp ? apiMocks.promoteGxpCertificateCurrent : apiMocks.promoteBusinessEligibilityCurrent
      : gxp ? apiMocks.upsertGxpCertificateLatestVersion : apiMocks.upsertBusinessEligibilityLatestVersion;
    list.mockResolvedValue({ items: ["A", "B"].map(id => ({ ...base, [idKey]: id })), issue_readiness: null });
    let resolveOld!: (value: unknown) => void;
    load.mockResolvedValueOnce({ ...base, [idKey]: "A", facility_name: "Initial A" })
      .mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }))
      .mockResolvedValueOnce({ ...base, [idKey]: "B", facility_name: "Current B" })
      .mockResolvedValueOnce({ ...base, [idKey]: "A", facility_name: "Current A generation", row_version: 9 });
    mutate.mockResolvedValue(null);
    renderApp([`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`]);
    await screen.findByText("Initial A");
    if (action === "edit") {
      fireEvent.click(screen.getByRole("button", { name: editLabel }));
      fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    } else {
      const promote = screen.getByRole("button", { name: "Đặt hiện hành" });
      act(() => { promote.click(); promote.click(); });
      expect(mutate).toHaveBeenCalledOnce();
    }
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2));
    fireEvent.click(within(screen.getByRole("table", { name: table })).getAllByRole("row")[2]);
    await screen.findByText("Current B");
    fireEvent.click(within(screen.getByRole("table", { name: table })).getAllByRole("row")[1]);
    await screen.findByText("Current A generation");
    await act(async () => resolveOld({ ...base, [idKey]: "A", facility_name: "Obsolete A readback", row_version: 8 }));
    expect(screen.getByText("Current A generation")).toBeInTheDocument();
    expect(screen.queryByText("Obsolete A readback")).not.toBeInTheDocument();
    expect(mutate).toHaveBeenCalledOnce();
    expect(load).toHaveBeenCalledTimes(4);
  });

  it.each([
    { kind: "gxp", action: "edit" }, { kind: "ddk", action: "edit" },
    { kind: "gxp", action: "promote" }, { kind: "ddk", action: "promote" },
  ] as const)("does not replay $kind $action canonical GET 409 after the version write was accepted", async ({ kind, action }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const gxp = kind === "gxp", idKey = gxp ? "certificate_id" : "business_eligibility_certificate_id";
    const tab = gxp ? "Giấy chứng nhận GxP" : "Giấy chứng nhận đủ điều kiện";
    const label = gxp ? "Cập nhật chứng nhận" : "Cập nhật GCN đủ điều kiện";
    const current = { [idKey]: "certificate-readback", site_id: "site-1", certificate_type: "GMP", latest_flag: true, certificate_number: "Original", row_version: 7, facility_name: "Readback owner", scopes: [], linked_gxp_certificates: [],
      action_readiness: [{ action_key: "edit_latest_version", label, available: true, expected_version: 7 }, { action_key: "promote_current", label: "Đặt hiện hành", available: true, expected_version: 7 }] };
    const list = gxp ? apiMocks.listSiteGxpCertificates : apiMocks.listSiteBusinessEligibilityCertificates;
    const load = gxp ? apiMocks.getGxpCertificateDetail : apiMocks.getBusinessEligibilityDetail;
    const mutate = action === "promote" ? gxp ? apiMocks.promoteGxpCertificateCurrent : apiMocks.promoteBusinessEligibilityCurrent
      : gxp ? apiMocks.upsertGxpCertificateLatestVersion : apiMocks.upsertBusinessEligibilityLatestVersion;
    list.mockResolvedValue({ items: [current], issue_readiness: null });
    load.mockResolvedValueOnce(current).mockRejectedValue(Object.assign(new Error("Canonical readback conflict"), { status: 409 }));
    mutate.mockResolvedValue({ row_version: 8 });
    renderApp([`/search?gxp_type=GMP&facility_tab=${encodeURIComponent(tab)}`]);
    await screen.findByRole("button", { name: label });
    if (action === "edit") {
      fireEvent.click(screen.getByRole("button", { name: label }));
      fireEvent.change(screen.getByLabelText(gxp ? "Số GCN" : "Số GCN ĐĐK"), { target: { value: "Unverified draft" } });
      fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    } else fireEvent.click(screen.getByRole("button", { name: "Đặt hiện hành" }));
    await screen.findByRole("alert");
    if (action === "edit") {
      expect(screen.getByLabelText(gxp ? "Số GCN" : "Số GCN ĐĐK")).toHaveValue("Unverified draft");
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    }
    expect(mutate).toHaveBeenCalledOnce();
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("refreshes only the selected certificate after an edit conflict and keeps the edit form open", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);
    apiMocks.listSiteGxpCertificates.mockResolvedValue({
      items: [{
        certificate_id: "cert-stale", site_id: "site-1", case_id: "case-1", certificate_type: "GMP", line_code: "A",
        context_match_kind: "exact_line", latest_flag: true, certificate_number: "GCN-OLD", issue_date: "2026-09-01",
        expiry_date: "2027-09-01", applicable_standard: "WHO-GMP", issuing_authority: null, status: "active",
      }],
    });
    const detail = {
      certificate_id: "cert-stale", row_version: 7, site_id: "site-1", case_id: "case-1", certificate_type: "GMP", line_code: "A",
      issuance_basis: "inspection_case", latest_flag: true, certificate_number: "GCN-OLD", issue_date: "2026-09-01", expiry_date: "2027-09-01",
      applicable_standard: "WHO-GMP", issuing_authority: null, status: "active", facility_name: "Nhà máy A", address: null,
      company_name: "Công ty A", company_legal_address: null, scope_summary: "Summary must not be edited", limitation_text: null,
      source_description: null, scopes: [{ id: "scope-1", scope_key: "alpha", scope_text: "Alpha", language_code: "vi", sort_order: 1 }],
      action_readiness: [{ action_key: "edit_latest_version", label: "Cập nhật chứng nhận", available: true, reason_code: null, required_permissions: ["certificate.edit"], expected_version: 7 }],
    };
    apiMocks.getGxpCertificateDetail.mockResolvedValueOnce(detail).mockResolvedValueOnce({ ...detail, row_version: 8, certificate_number: "GCN-NEW" });
    apiMocks.upsertGxpCertificateLatestVersion.mockRejectedValue(Object.assign(new Error("409 conflict"), { status: 409 }));

    renderApp(["/search?facility_tab=Gi%E1%BA%A5y%20ch%E1%BB%A9ng%20nh%E1%BA%ADn%20GxP"]);

    fireEvent.click(await screen.findByRole("button", { name: "Cập nhật chứng nhận" }));
    const dialog = screen.getByRole("dialog", { name: "Sửa giấy chứng nhận GxP" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() => expect(apiMocks.getGxpCertificateDetail).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("alert")).toHaveTextContent("Dữ liệu chứng nhận đã thay đổi");
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.listSiteGxpCertificates).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("dialog", { name: "Sửa giấy chứng nhận GxP" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lưu thay đổi" })).toBeDisabled();
    expect(screen.getByText("GCN-NEW")).toBeInTheDocument();
  });

  it("renders the business eligibility workspace as list plus detail with linked GxP basis", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);
    apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({
      items: [
        {
          business_eligibility_certificate_id: "dkkd-5",
          site_id: "site-1",
          company_id: "company-1",
          latest_flag: true,
          certificate_number: "1201/ĐKKDD-BYT",
          issued_on: "2025-06-09",
          issuance_sequence_text: "5",
          current_status_text: "Chưa cấp chứng chỉ",
        },
      ],
    });
    apiMocks.getBusinessEligibilityDetail.mockResolvedValue({
      business_eligibility_certificate_id: "dkkd-5",
      site_id: "site-1",
      company_id: "company-1",
      latest_flag: true,
      certificate_number: "1201/ĐKKDD-BYT",
      issued_on: "2025-06-09",
      decision_reference: "QĐ-1201",
      issuance_sequence_text: "5",
      issuance_history_text: "Lần 1, Lần 2, Lần 3, Lần 4, Lần 5",
      company_name: "Công ty A",
      company_legal_address: "123 Trụ sở chính",
      facility_name: "Nhà máy A",
      address: "KCN A",
      professional_responsible_person_name: "Nguyễn Khắc Minh",
      quality_assurance_person_name: "Võ Việt Hùng",
      professional_qualification_text: "Dược sĩ đại học",
      professional_license_number: "2241/BD-CCHND",
      professional_license_issued_on: "2013-08-08",
      professional_license_issuer: "Sở Y tế",
      responsible_license_issued_on: "2020-07-14",
      responsible_license_issuer: "Sở Y tế Hà Tĩnh",
      business_activity_text: "Bán buôn thuốc",
      current_status_text: "Chưa cấp chứng chỉ",
      handled_by_name: "Hà Hoàng Phương",
      application_dossier_reference: "HS-001",
      replaces_certificate_number: "703/ĐKKDD-BYT",
      replaced_by_certificate_number: null,
      linked_gxp_certificates: [
        {
          certificate_id: "cert-a-new",
          certificate_type: "GMP",
          line_code: "A",
          certificate_number: "195/GCN-QLD",
          issue_date: "2025-04-17",
          link_role: "source_certificate",
        },
      ],
    });

    renderApp(["/search?facility_tab=Gi%E1%BA%A5y%20ch%E1%BB%A9ng%20nh%E1%BA%ADn%20%C4%91%E1%BB%A7%20%C4%91i%E1%BB%81u%20ki%E1%BB%87n"]);

    expect(await screen.findByRole("heading", { name: "Danh mục GCN đủ điều kiện" })).toBeInTheDocument();
    expect(document.querySelector(".eligibility-workspace-split.master-detail-split.master-detail-split-eligibility")).not.toBeNull();
    expect(document.querySelector(".certificate-list-panel.master-list-pane")).not.toBeNull();
    expect(document.querySelector(".certificate-detail-panel.detail-pane")).not.toBeNull();
    expect(screen.getByRole("columnheader", { name: "Số GCN" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Lần" })).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: "Danh mục GCN đủ điều kiện" })).getByText("1201/ĐKKDD-BYT")).toBeInTheDocument();
    expect(await screen.findByText("Nguyễn Khắc Minh")).toBeInTheDocument();
    expect(screen.getByText("Võ Việt Hùng")).toBeInTheDocument();
    expect(screen.getByText("703/ĐKKDD-BYT")).toBeInTheDocument();
    expect(screen.getByText(/GMP A · 195\/GCN-QLD · 17-04-2025/)).toBeInTheDocument();
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(apiMocks.listSiteBusinessEligibilityCertificates).toHaveBeenCalledTimes(1);
    expect(apiMocks.getBusinessEligibilityDetail).toHaveBeenCalledTimes(1);
  });

  it("owns source evidence by selected ĐĐK UUID, aborts late A and leaves focus and canonical links independent", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [] }));
    const item = { site_id: "site-1", company_id: "company-1", certificate_number: "SAME-DDK", latest_flag: true, issued_on: null };
    apiMocks.listSiteBusinessEligibilityCertificates.mockResolvedValue({ items: ["ddk-A", "ddk-B"].map(id => ({ ...item, business_eligibility_certificate_id: id })), issue_readiness: null });
    apiMocks.getBusinessEligibilityDetail.mockImplementation(id => Promise.resolve({
      ...item, business_eligibility_certificate_id: id, row_version: 7, facility_name: `Detail ${id}`,
      linked_gxp_certificates: [{ certificate_id: "canonical-basis", certificate_type: "GMP", line_code: "A", certificate_number: "CANONICAL-BASIS", issue_date: null }], action_readiness: [],
    }));
    let resolveA!: (value: unknown) => void;
    apiMocks.getBusinessEligibilityGxpSourceEvidence.mockImplementationOnce(() => new Promise(resolve => { resolveA = resolve; }))
      .mockImplementation(id => Promise.resolve({ business_eligibility_certificate_id: id, source_status: "not_in_imported_source", evidence_kind: "original_excel_cells_source_only", canonical_links_included: false, groups: [] }));
    renderApp([`/search?facility_tab=${encodeURIComponent("Giấy chứng nhận đủ điều kiện")}`]);
    await waitFor(() => expect(apiMocks.getBusinessEligibilityGxpSourceEvidence).toHaveBeenCalledTimes(1));
    const rows = within(screen.getByRole("table", { name: "Danh mục GCN đủ điều kiện" })).getAllByRole("row").slice(1);
    act(() => rows[0].focus());
    fireEvent.keyDown(rows[0], { key: "ArrowDown" });
    expect(rows[1]).toHaveFocus();
    expect(apiMocks.getBusinessEligibilityGxpSourceEvidence).toHaveBeenCalledTimes(1);
    const oldSignal = apiMocks.getBusinessEligibilityGxpSourceEvidence.mock.calls[0][4];
    fireEvent.keyDown(rows[1], { key: "Enter" });
    await screen.findByText("Detail ddk-B");
    await screen.findByText(/không nằm trong nguồn Excel/);
    expect(oldSignal.aborted).toBe(true);
    await act(async () => resolveA({ business_eligibility_certificate_id: "ddk-A", source_status: "legacy_identity_missing", evidence_kind: "original_excel_cells_source_only", canonical_links_included: false, groups: [] }));
    expect(screen.queryByText(/chưa có định danh legacy/)).not.toBeInTheDocument();
    expect(screen.getByText(/CANONICAL-BASIS/)).toBeInTheDocument();
    expect(apiMocks.getBusinessEligibilityGxpSourceEvidence.mock.calls.map(call => call[0])).toEqual(["ddk-A", "ddk-B"]);
    expect(apiMocks.issueBusinessEligibility).not.toHaveBeenCalled();
    expect(apiMocks.upsertBusinessEligibilityLatestVersion).not.toHaveBeenCalled();
    expect(apiMocks.promoteBusinessEligibilityCurrent).not.toHaveBeenCalled();
  });

  it("shows certificate-tab empty states without rendering fake detail forms", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(null);
    apiMocks.listSiteGxpCertificates.mockResolvedValue({ items: [] });

    renderApp(["/search?facility_tab=Gi%E1%BA%A5y%20ch%E1%BB%A9ng%20nh%E1%BA%ADn%20GxP"]);

    expect(await screen.findByText("Chưa có giấy chứng nhận GxP")).toBeInTheDocument();
    expect(screen.queryByText("Nguồn gốc")).not.toBeInTheDocument();
  });

  it("keeps q distinct from facility_name and exposes it as an active filter", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?q=KT-2026-001&facility_name=Factory%20Alpha"]);

    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalled());
    expect(apiMocks.searchFacilities.mock.calls[0][0]).toMatchObject({ q: "KT-2026-001", facility_name: "Factory Alpha" });
    expect(await screen.findByText("Từ khóa: KT-2026-001")).toBeInTheDocument();
  });

  it("resolves Dashboard GLP Case UUID to verified Site/GxP/line and history", async () => {
    const resultKey = "site-1:GLP:canonical:line-glp";
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.getDashboardSummary.mockResolvedValue({
      total_facilities: 1, total_cases: 1, active_cases: 1, waiting_inspection: 0,
      waiting_certificate_decision: 0, active_certificates: 0, expiring_certificates_90_days: 0,
      incomplete_changes: 0,
      queue: [{ case_id: "case-glp", site_id: "site-1", result_key: resultKey, facility_name: "Factory GLP", company_name: "Company", gxp_type: "GLP", state: "planned", reference_code: "KT-2026-GLP-001", opened_year: 2026 }],
    });
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: resultKey, gxp_type: "GLP", production_line_id: "line-glp", line_code: "A" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [{ id: "case-glp", source_type: "case", title: "GLP case", occurred_on: "2026-01-01", state: "planned" }] }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({
      case_summary: {
        ...buildCaseWorkspace().case_summary,
        id: "case-glp", site_id: "site-1", gxp_type: "GLP",
        production_line_id: "line-glp", production_line_code: "A", production_line_identity_state: "canonical",
      },
    }));

    renderApp(["/"]);
    const link = await screen.findByRole("link", { name: "KT-2026-GLP-001" });
    expect(link).toHaveAttribute("href", "/cases/case-glp");
    fireEvent.click(link);

    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.some(([id]) => id === "case-glp")).toBe(true));
    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.some(([filters]) => filters?.gxp_type === "GLP")).toBe(true));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.some(call =>
      call[0] === "site-1" && call[3] === "GLP" && call[6] === "line-glp")).toBe(true));
  });

  it("resolves an explicit result_key on a later page without selecting page one", async () => {
    const target = buildSearchResult({ result_key: "site-1:GLP:canonical:line-target", gxp_type: "GLP", production_line_id: "line-target", line_code: "A" });
    const firstPage = Array.from({ length: 100 }, (_, index) => buildSearchResult({
      result_key: `site-1:GLP:canonical:line-${index}`,
      gxp_type: "GLP",
      production_line_id: `line-${index}`,
      line_code: "A",
    }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: firstPage, total_count: 101, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: [target], total_count: 101, offset: 100, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?gxp_type=GLP&result_key=site-1%3AGLP%3Acanonical%3Aline-target"]);

    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-target"));
    expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].offset)).toEqual([0, 100]);
  });

  it.each([
    ["canonical UUID", "production_line_id=p2"],
    ["Site UUID", "site_id=site-2"],
    ["line hint", "line_code=B"],
    ["GxP context", "context_gxp=GLP"],
  ])("fails safe for an exact result_key with a contradictory %s", async (_label, contradictoryHint) => {
    const target = buildSearchResult({
      result_key: "site-1:GMP:canonical:p1",
      production_line_id: "p1",
      production_line_identity_state: "canonical",
      line_code: "A",
    });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [target], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp([`/search?result_key=site-1%3AGMP%3Acanonical%3Ap1&${contradictoryHint}`]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("accepts exact result_key with mutually consistent canonical identity hints", async () => {
    const target = buildSearchResult({
      result_key: "site-1:GMP:canonical:p1",
      production_line_id: "p1",
      production_line_identity_state: "canonical",
      line_code: "A",
    });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [target], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?result_key=site-1%3AGMP%3Acanonical%3Ap1&site_id=site-1&context_gxp=GMP&production_line_id=p1&line_code=A"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p1"));
  });

  it("fails safe when an explicit result_key is stale instead of opening the first row", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:other" })], total_count: 1, offset: 0, limit: 100 });

    renderApp(["/search?result_key=site-1%3AGMP%3Acanonical%3Amissing"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
    expect(screen.getByRole("row", { name: /1\.1A/ })).toHaveAttribute("aria-selected", "false");

    fireEvent.click(screen.getByText("1.1A"));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps a stale explicit result key terminal after multi-page exhaustion", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: Array.from({ length: 100 }, (_, index) => buildSearchResult({ result_key: `site-1:GMP:canonical:other-${index}` })), total_count: 101, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:other-final" })], total_count: 101, offset: 100, limit: 100 });

    renderApp(["/search?result_key=site-1%3AGMP%3Acanonical%3Amissing"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].offset)).toEqual([0, 100]);
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("loads the exact deep-linked line and history in the shared pane without overriding facility or event tabs", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:line-uuid-1" })], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [
      { ...buildWorkspace().history[0], id: "case-other", occurred_on: "2026-01-01", state: "planned" },
      { ...buildWorkspace().history[0], id: "case-target", occurred_on: "2026-01-02", state: "planned" },
    ] }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace({ case_summary: { ...buildCaseWorkspace().case_summary, id: "case-target" } }));

    const { container } = renderApp(["/search?result_key=site-1%3AGMP%3Acanonical%3Aline-uuid-1&history_id=case-target&facility_tab=Th%C3%B4ng%20tin%20chung&event_tab=Ki%E1%BB%83m%20tra"]);
    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-target"));
    expect(container.querySelectorAll(".history-table")).toHaveLength(1);
    expect(container.querySelector(".search-master-history .history-table tr.selected")).toHaveTextContent("02-01-2026");
    expect(container.querySelector(".facility-table tr.selected")).not.toBeNull();
    expect(screen.getByRole("tab", { name: "Thông tin chung" })).toHaveAttribute("aria-selected", "true");
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-uuid-1");
    fireEvent.click(screen.getByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" }));
    expect(await screen.findByRole("heading", { name: "Kế hoạch kiểm tra" })).toBeInTheDocument();
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
    expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1);
  });

  it("does not substitute the first history item for a stale deep-link history id", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [{ id: "case-other", source_type: "case", title: "Other", occurred_on: "2026-01-01", state: "planned" }] }));

    renderApp(["/search?history_id=case-missing"]);
    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy hồ sơ được liên kết");
    expect(apiMocks.getCaseWorkspace).not.toHaveBeenCalled();
    await flushSearchUrlSync();
    expect(apiMocks.getCaseWorkspace).not.toHaveBeenCalled();
  });

  it("rehydrates a later same-route deep link without clobbering its tabs or target", async () => {
    const first = buildSearchResult({ result_key: "site-1:GMP:canonical:line-first", production_line_id: "line-first" });
    const second = buildSearchResult({ result_key: "site-1:GLP:canonical:line-second", gxp_type: "GLP", production_line_id: "line-second" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockImplementation((params: { gxp_type: string; q?: string }) => Promise.resolve({
      items: [params.q === "B" ? second : first], total_count: 1, offset: 0, limit: 100,
    }));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ history: [{ id: "case-2", source_type: "case", title: "Case two", occurred_on: "2026-01-02", state: "planned" }] }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());

    render(
      <MemoryRouter initialEntries={["/search?q=A&gxp_type=GMP&result_key=site-1%3AGMP%3Acanonical%3Aline-first&facility_tab=Th%C3%B4ng%20tin%20chung"]}>
        <SearchRouteNavigator to="/search?q=B&gxp_type=GLP&result_key=site-1%3AGLP%3Acanonical%3Aline-second&history_id=case-2&facility_tab=C%C3%A1c%20%C4%91%E1%BB%A3t%20ki%E1%BB%83m%20tra%20%26%20thay%20%C4%91%E1%BB%95i&event_tab=Ki%E1%BB%83m%20tra" />
        <App />
      </MemoryRouter>,
    );
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-first"));
    await act(async () => { await Promise.resolve(); });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Đi tới ngữ cảnh khác" })); });
    await waitFor(() => expect(screen.getByTestId("route-location")).toHaveTextContent("gxp_type=GLP"));
    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.some((call) => call[0].gxp_type === "GLP")).toBe(true));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-second"));
    await waitFor(() => expect(apiMocks.getCaseWorkspace.mock.calls.at(-1)?.[0]).toBe("case-2"));
    expect(apiMocks.searchFacilities.mock.calls.at(-1)?.[0]).toMatchObject({ q: "B", gxp_type: "GLP" });
    expect(screen.getByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("button", { name: "Kiểm tra thực tế" })).toHaveAttribute("aria-current", "step");
    const selectedTab = screen.getByRole("tab", { name: "Các đợt kiểm tra & Thay đổi" });
    expect(selectedTab).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("tabpanel", { name: "Các đợt kiểm tra & Thay đổi" })).toHaveAttribute("id", selectedTab.getAttribute("aria-controls"));
    expect(within(screen.getByRole("tablist", { name: "Tab nghiệp vụ cơ sở" })).getAllByRole("tab").filter((tab) => tab.tabIndex === 0)).toHaveLength(1);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Quay lại ngữ cảnh trước" })); });
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("line-first"));
    expect(apiMocks.searchFacilities.mock.calls.at(-1)?.[0]).toMatchObject({ q: "A", gxp_type: "GMP" });
  });

  it("resolves canonical compatibility hints by UUID rather than shared line code", async () => {
    const firstCanonical = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    const secondCanonical = buildSearchResult({ result_key: "site-1:GMP:canonical:p2", production_line_id: "p2", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [firstCanonical, secondCanonical], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?site_id=site-1&context_gxp=GMP&production_line_id=p2"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p2"));
  });

  it("R13 resolves a production_line_id-only URL as an explicit canonical target", async () => {
    const p1 = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    const p2 = buildSearchResult({ result_key: "site-1:GMP:canonical:p2", production_line_id: "p2", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [p1, p2], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?production_line_id=p2"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p2"));
    expect(apiMocks.getFacilityWorkspace.mock.calls.some((call) => call[6] === "p1")).toBe(false);
  });

  it("R14 keeps a stale production_line_id-only URL terminal and does not open the first row", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult({ production_line_id: "p1", line_code: "A" })], total_count: 1, offset: 0, limit: 100 });

    renderApp(["/search?production_line_id=missing"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
    expect(screen.getByRole("row", { name: /1\.1A/ })).toHaveAttribute("aria-selected", "false");
  });

  it("R15 resolves a line_code-only URL only to its unique legacy-unlinked context", async () => {
    const canonical = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    const legacy = buildSearchResult({ result_key: "site-1:GMP:legacy:A", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [canonical, legacy], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?line_code=A"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull());
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe("A");
    expect(apiMocks.getFacilityWorkspace.mock.calls.some((call) => call[6] === "p1")).toBe(false);
  });

  it("R16 fails safe for an ambiguous line_code-only URL", async () => {
    const firstLegacy = buildSearchResult({ result_key: "site-1:GMP:legacy:A:one", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    const secondLegacy = buildSearchResult({ result_key: "site-1:GLP:legacy:A:two", gxp_type: "GMP", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [firstLegacy, secondLegacy], total_count: 2, offset: 0, limit: 100 });

    renderApp(["/search?line_code=A"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("R17 normalizes a legacy line hint before resolving its unique context", async () => {
    const legacy = buildSearchResult({ result_key: "site-1:GMP:legacy:A", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [legacy], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?site_id=site-1&context_gxp=GMP&line_code=%20A%20"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull());
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe("A");
  });

  it("R18 treats a blank line_code as no legacy identity and never synthesizes a UUID", async () => {
    const canonical = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [canonical], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?line_code=%20%20%20"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p1"));
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe("A");
  });

  it("R19 resolves a GLP production_line_id-only target without synthesizing a GMP filter", async () => {
    const gmp = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    const glp = buildSearchResult({ result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [gmp, glp], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?production_line_id=p2"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[3]).toBe("GLP"));
    expect(apiMocks.searchFacilities.mock.calls[0][0].gxp_type).toBeNull();
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p2");
  });

  it("R20 resolves a GLP line_code-only target without selecting a same-code canonical row", async () => {
    const canonical = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    const legacyGlp = buildSearchResult({ result_key: "site-1:GLP:legacy:A", gxp_type: "GLP", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [canonical, legacyGlp], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?line_code=A"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[3]).toBe("GLP"));
    expect(apiMocks.searchFacilities.mock.calls[0][0].gxp_type).toBeNull();
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull();
  });

  it("R21 lets context_gxp constrain a production_line_id target without injecting gxp_type", async () => {
    const gmp = buildSearchResult({ result_key: "site-1:GMP:canonical:p2", production_line_id: "p2", line_code: "A" });
    const glp = buildSearchResult({ result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [glp], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?site_id=site-1&context_gxp=GLP&production_line_id=p2"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[3]).toBe("GLP"));
    expect(apiMocks.searchFacilities.mock.calls[0][0]).toMatchObject({ gxp_type: "GLP" });
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe(glp.production_line_id);
    expect(gmp.gxp_type).toBe("GMP");
  });

  it("R22 fails safe after discovering a second compatible legacy line on a later page", async () => {
    const firstPage = [
      buildSearchResult({ result_key: "site-1:GMP:legacy:A:one", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" }),
      ...Array.from({ length: 99 }, (_, index) => buildSearchResult({ result_key: `site-1:GMP:canonical:other-${index}`, production_line_id: `other-${index}`, line_code: "B" })),
    ];
    const secondLegacy = buildSearchResult({ result_key: "site-2:GMP:legacy:A:two", site_id: "site-2", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: firstPage, total_count: 101, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: [secondLegacy], total_count: 101, offset: 100, limit: 100 });

    renderApp(["/search?line_code=A"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].offset)).toEqual([0, 100]);
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("R23 resolves a unique compatibility hint only after exhausting later pages", async () => {
    const firstPage = [
      buildSearchResult({ result_key: "site-1:GMP:legacy:A", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" }),
      ...Array.from({ length: 99 }, (_, index) => buildSearchResult({ result_key: `site-1:GMP:canonical:other-${index}`, production_line_id: `other-${index}`, line_code: "B" })),
    ];
    let resolveSecondPage!: (value: { items: ReturnType<typeof buildSearchResult>[]; total_count: number; offset: number; limit: number }) => void;
    const secondPage = new Promise<{ items: ReturnType<typeof buildSearchResult>[]; total_count: number; offset: number; limit: number }>((resolve) => { resolveSecondPage = resolve; });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: firstPage, total_count: 101, offset: 0, limit: 100 })
      .mockReturnValueOnce(secondPage);
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?line_code=A"]);

    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
    resolveSecondPage({ items: [buildSearchResult({ result_key: "site-1:GMP:canonical:final", production_line_id: "final", line_code: "B" })], total_count: 101, offset: 100, limit: 100 });
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull());
    expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].offset)).toEqual([0, 100, 0]);
  });

  it("R24 fails safe when a UUID-only target spans more than one regulatory context", async () => {
    const gmp = buildSearchResult({ result_key: "site-1:GMP:canonical:p2", production_line_id: "p2", line_code: "A" });
    const glp = buildSearchResult({ result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [gmp, glp], total_count: 2, offset: 0, limit: 100 });

    renderApp(["/search?production_line_id=p2"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("R25 fails closed for contradictory explicit gxp_type and context_gxp hints", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));

    renderApp(["/search?gxp_type=GMP&context_gxp=GLP&production_line_id=p2"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("không hợp lệ hoặc mâu thuẫn");
    expect(apiMocks.searchFacilities).not.toHaveBeenCalled();
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("R26 resolves an exact GLP result_key without a synthesized GMP filter", async () => {
    const glp = buildSearchResult({ result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [glp], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?result_key=site-1%3AGLP%3Acanonical%3Ap2"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[3]).toBe("GLP"));
    expect(apiMocks.searchFacilities.mock.calls[0][0].gxp_type).toBeNull();
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p2");
  });

  it("R27 keeps ordinary pagination available after an exact target resolves on page one", async () => {
    const target = buildSearchResult({ result_key: "site-1:GMP:canonical:target", production_line_id: "target", facility_name: "Target GMP" });
    const firstPage = [target, ...Array.from({ length: 99 }, (_, index) => buildSearchResult({
      result_key: `site-1:GMP:canonical:first-${index}`,
      production_line_id: `first-${index}`,
      facility_name: `First GMP ${index}`,
    }))];
    const secondPage = Array.from({ length: 100 }, (_, index) => buildSearchResult({
      result_key: `site-1:GMP:canonical:second-${index}`,
      production_line_id: `second-${index}`,
      facility_name: `Second GMP ${index}`,
    }));
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: firstPage, total_count: 201, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: secondPage, total_count: 201, offset: 100, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?gxp_type=GMP&result_key=site-1%3AGMP%3Acanonical%3Atarget"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("target"));
    const scrollRegion = screen.getByTestId("facility-table-scroll");
    Object.defineProperties(scrollRegion, {
      scrollTop: { configurable: true, value: 260 },
      clientHeight: { configurable: true, value: 200 },
      scrollHeight: { configurable: true, value: 400 },
    });
    fireEvent.scroll(scrollRegion);

    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].offset)).toEqual([0, 100]));
    expect(apiMocks.searchFacilities.mock.calls.every((call) => call[0].gxp_type === "GMP")).toBe(true);
  });

  it("R28 reconciles an unfiltered cross-GxP lookup into a coherent settled result universe", async () => {
    const gmpLookupOnly = buildSearchResult({
      result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", facility_name: "Lookup-only GMP",
    });
    const glpTarget = buildSearchResult({
      result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2", facility_name: "Settled GLP target",
    });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockImplementation((params: { gxp_type: string | null }) => Promise.resolve(
      params.gxp_type === "GLP"
        ? { items: [glpTarget], total_count: 1, offset: 0, limit: 100 }
        : { items: [gmpLookupOnly, glpTarget], total_count: 2, offset: 0, limit: 100 },
    ));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?production_line_id=p2"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p2"));
    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].gxp_type)).toEqual([null, "GLP"]));
    expect(await screen.findByRole("cell", { name: "Settled GLP target" })).toBeInTheDocument();
    expect(screen.queryByText("Lookup-only GMP")).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "GLP" })).toHaveAttribute("aria-selected", "true");
  });

  it("R29 restarts settled pagination at the settled GxP offset rather than an unfiltered lookup offset", async () => {
    const target = buildSearchResult({
      result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2", facility_name: "GLP target",
    });
    const settledFirstPage = [
      target,
      buildSearchResult({ result_key: "site-1:GLP:canonical:p3", gxp_type: "GLP", production_line_id: "p3", facility_name: "GLP second" }),
    ];
    const settledSecondPage = [buildSearchResult({ result_key: "site-1:GLP:canonical:p4", gxp_type: "GLP", production_line_id: "p4", facility_name: "GLP third" })];
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockImplementation((params: { gxp_type: string | null; offset: number }) => Promise.resolve(
      params.gxp_type === null
        ? { items: [buildSearchResult({ facility_name: "Lookup GMP" }), target], total_count: 101, offset: 0, limit: 100 }
        : params.offset === 0
          ? { items: settledFirstPage, total_count: 3, offset: 0, limit: 100 }
          : { items: settledSecondPage, total_count: 3, offset: 2, limit: 100 },
    ));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?result_key=site-1%3AGLP%3Acanonical%3Ap2"]);

    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.map((call) => [call[0].gxp_type, call[0].offset])).toEqual([[null, 0], ["GLP", 0]]));
    // The request has started; wait for its rows to commit before scrolling.
    expect(await screen.findByText("GLP second")).toBeInTheDocument();
    const scrollRegion = screen.getByTestId("facility-table-scroll");
    Object.defineProperties(scrollRegion, {
      scrollTop: { configurable: true, value: 260 },
      clientHeight: { configurable: true, value: 200 },
      scrollHeight: { configurable: true, value: 400 },
    });
    fireEvent.scroll(scrollRegion);

    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.map((call) => [call[0].gxp_type, call[0].offset])).toEqual([[null, 0], ["GLP", 0], ["GLP", 2]]));
    expect(await screen.findByText("GLP third")).toBeInTheDocument();
  });

  it("R30 resolves an exact page-two target and continues from the settled query's later page", async () => {
    const firstPage = Array.from({ length: 100 }, (_, index) => buildSearchResult({
      result_key: `site-1:GLP:canonical:first-${index}`,
      gxp_type: "GLP",
      production_line_id: `first-${index}`,
    }));
    const target = buildSearchResult({ result_key: "site-1:GLP:canonical:target", gxp_type: "GLP", production_line_id: "target", facility_name: "Page two GLP target" });
    const secondPage = [target, ...Array.from({ length: 99 }, (_, index) => buildSearchResult({
      result_key: `site-1:GLP:canonical:second-${index}`,
      gxp_type: "GLP",
      production_line_id: `second-${index}`,
    }))];
    const thirdPage = [buildSearchResult({ result_key: "site-1:GLP:canonical:third", gxp_type: "GLP", production_line_id: "third", facility_name: "Page three GLP" })];
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities
      .mockResolvedValueOnce({ items: firstPage, total_count: 201, offset: 0, limit: 100 })
      .mockResolvedValueOnce({ items: secondPage, total_count: 201, offset: 100, limit: 100 })
      .mockResolvedValueOnce({ items: thirdPage, total_count: 201, offset: 200, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?gxp_type=GLP&result_key=site-1%3AGLP%3Acanonical%3Atarget"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("target"));
    const scrollRegion = screen.getByTestId("facility-table-scroll");
    Object.defineProperties(scrollRegion, {
      scrollTop: { configurable: true, value: 260 },
      clientHeight: { configurable: true, value: 200 },
      scrollHeight: { configurable: true, value: 400 },
    });
    fireEvent.scroll(scrollRegion);

    await waitFor(() => expect(apiMocks.searchFacilities.mock.calls.map((call) => call[0].offset)).toEqual([0, 100, 200]));
    expect(await screen.findByText("Page three GLP")).toBeInTheDocument();
  });

  it("R31 settles a reconciled target without repeated search or workspace requests", async () => {
    const target = buildSearchResult({ result_key: "site-1:GLP:canonical:p2", gxp_type: "GLP", production_line_id: "p2" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockImplementation((params: { gxp_type: string | null }) => Promise.resolve(
      params.gxp_type === "GLP"
        ? { items: [target], total_count: 1, offset: 0, limit: 100 }
        : { items: [buildSearchResult({ production_line_id: "p1" }), target], total_count: 2, offset: 0, limit: 100 },
    ));
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?production_line_id=p2"]);

    await waitFor(() => expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBe("p2"));
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(2);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(1);
  });

  it("R32 keeps a stale explicit target terminal when ordinary transport is no longer globally blocked", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({
      items: [buildSearchResult({ result_key: "site-1:GMP:canonical:other", production_line_id: "other" })],
      total_count: 1,
      offset: 0,
      limit: 100,
    });

    renderApp(["/search?result_key=site-1%3AGMP%3Acanonical%3Amissing"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
    expect(screen.getByRole("row", { name: /1\.1A/ })).toHaveAttribute("aria-selected", "false");
  });

  it("resolves legacy compatibility hints without selecting a same-code canonical row", async () => {
    const canonical = buildSearchResult({ result_key: "site-1:GMP:canonical:p1", production_line_id: "p1", line_code: "A" });
    const legacy = buildSearchResult({ result_key: "site-1:GMP:legacy:A", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [canonical, legacy], total_count: 2, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());

    renderApp(["/search?site_id=site-1&context_gxp=GMP&line_code=A"]);

    await waitFor(() => expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[6]).toBeNull());
    expect(apiMocks.getFacilityWorkspace.mock.calls.at(-1)?.[4]).toBe("A");
  });

  it("fails safe when compatibility hints are ambiguous", async () => {
    const legacy = buildSearchResult({ result_key: "site-1:GMP:legacy:A:one", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    const duplicate = buildSearchResult({ result_key: "site-1:GMP:legacy:A:two", production_line_id: null, production_line_identity_state: "legacy_unlinked", line_code: "A" });
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [legacy, duplicate], total_count: 2, offset: 0, limit: 100 });

    renderApp(["/search?site_id=site-1&context_gxp=GMP&line_code=A"]);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ngữ cảnh được liên kết");
    expect(apiMocks.getFacilityWorkspace).not.toHaveBeenCalled();
  });

  it("serializes create Change Request submissions before pending render", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_change_request" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createChangeRequest.mockImplementation(() => new Promise(() => {}));
    renderApp(["/search"]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Thay đổi" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Thay đổi" }));
    const dialog = await screen.findByRole("dialog", { name: "Tạo yêu cầu thay đổi" });
    const form = within(dialog).getByRole("button", { name: "Tạo yêu cầu thay đổi" }).closest("form")!;
    act(() => { fireEvent.submit(form); fireEvent.submit(form); });
    expect(apiMocks.createChangeRequest).toHaveBeenCalledOnce();
  });

  it("blocks create Change Request after success when canonical readback fails", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_change_request" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createChangeRequest.mockResolvedValue({ change_request_id: "change-new", row_version: 1 });
    apiMocks.getChangeRequestWorkspace.mockRejectedValue(new Error("unavailable"));
    renderApp(["/search"]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Thay đổi" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Thay đổi" }));
    const dialog = await screen.findByRole("dialog", { name: "Tạo yêu cầu thay đổi" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Phạm vi yêu cầu thay đổi" }), { target: { value: "Draft" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo yêu cầu thay đổi" }));
    await within(dialog).findByRole("alert");
    expect(within(dialog).getByRole("textbox", { name: "Phạm vi yêu cầu thay đổi" })).toHaveValue("Draft");
    expect(within(dialog).getByRole("button", { name: "Tạo yêu cầu thay đổi" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Hủy" }));
    fireEvent.click(screen.getByRole("button", { name: "Thay đổi" }));
    const reopened = await screen.findByRole("dialog", { name: "Tạo yêu cầu thay đổi" });
    expect(within(reopened).getByRole("button", { name: "Tạo yêu cầu thay đổi" })).toBeDisabled();
    expect(within(reopened).getByRole("alert")).toHaveTextContent("Chưa xác minh");
    expect(apiMocks.createChangeRequest).toHaveBeenCalledOnce();
  });

  it.each(["wrong-id", "wrong-site"] as const)("does not accept %s create readback as verification", async mismatch => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace({ action_readiness: buildWorkspace().action_readiness.map(item => item.action_key === "create_change_request" ? { ...item, readiness_status: "available" } : item) }));
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createChangeRequest.mockResolvedValue({ change_request_id: "change-new", row_version: 1 });
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace({ id: mismatch === "wrong-id" ? "other" : "change-new", site_id: mismatch === "wrong-site" ? "other-site" : "site-1" }));
    renderApp(["/search"]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Thay đổi" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Thay đổi" }));
    const dialog = await screen.findByRole("dialog", { name: "Tạo yêu cầu thay đổi" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo yêu cầu thay đổi" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("không khớp");
    expect(within(dialog).getByRole("button", { name: "Tạo yêu cầu thay đổi" })).toBeDisabled();
    expect(apiMocks.createChangeRequest).toHaveBeenCalledOnce();
  });

  it("creates a change request from backend facility readiness and selects the canonical workspace", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    const readyWorkspace = buildWorkspace({
      action_readiness: buildWorkspace().action_readiness.map((item) =>
        item.action_key === "create_change_request"
          ? {
              ...item,
              readiness_status: "available",
              detail: "Có thể tạo yêu cầu thay đổi cho cơ sở đang chọn.",
              required_permissions: ["change_request.edit"],
            }
          : item,
      ),
    });
    const afterWorkspace = buildWorkspace({
      history: [
        {
          id: "change-new",
          source_type: "change_request",
          reference_code: null,
          event_type: "Thay đổi",
          gxp_type: null,
          standard: "Đổi kho",
          occurred_on: "2026-10-05",
          state: "received",
        },
        ...buildWorkspace().history,
      ],
    });
    apiMocks.getFacilityWorkspace.mockResolvedValueOnce(readyWorkspace).mockResolvedValue(afterWorkspace);
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.createChangeRequest.mockResolvedValue({
      change_request_id: "change-new",
      row_version: 1,
      state: "received",
      audit_event_id: "audit-change-new",
      change_detail_id: null,
      change_approval_id: null,
    });
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(
      buildChangeRequestWorkspace({
        id: "change-new",
        row_version: 1,
        legacy_change_request_id: null,
        scope_label: "Đổi kho",
        description: "Điều chỉnh kho bảo quản",
        submitted_on: "2026-10-05",
        requester_name: "QA",
        state: "received",
      }),
    );

    renderApp(["/search"]);

    await waitFor(() => expect(screen.getByRole("button", { name: "Thay đổi" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Thay đổi" }));
    const dialog = await screen.findByRole("dialog", { name: "Tạo yêu cầu thay đổi" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Phạm vi yêu cầu thay đổi" }), { target: { value: "Đổi kho" } });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Mô tả yêu cầu thay đổi" }), { target: { value: "Điều chỉnh kho bảo quản" } });
    fireEvent.change(within(dialog).getByLabelText("Ngày tạo yêu cầu thay đổi"), { target: { value: "2026-10-05" } });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Người tạo yêu cầu thay đổi" }), { target: { value: "QA" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Tạo yêu cầu thay đổi" }));

    await waitFor(() => expect(apiMocks.createChangeRequest).toHaveBeenCalledTimes(1));
    expect(apiMocks.createChangeRequest).toHaveBeenCalledWith(
      "site-1",
      {
        scope_label: "Đổi kho",
        description: "Điều chỉnh kho bảo quản",
        submitted_on: "2026-10-05",
        requester_name: "QA",
      },
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledWith(
      "change-new",
      expect.any(Object),
      true,
      null,
    ));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Tạo yêu cầu thay đổi" })).not.toBeInTheDocument());
    expect(await screen.findByText("Điều chỉnh kho bảo quản")).toBeInTheDocument();
  });

  it("issues an adjusted GxP certificate from backend successor readiness and refreshes authoritative workspaces", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.issueChangeRequestCertificateSuccessor.mockResolvedValue({
      change_request_id: "change-1",
      row_version: 5,
      state: "under_review",
      source_affected_artifact_id: "affected-cert-1",
      issued_artifact_link_id: "issued-cert-1",
      certificate_id: "cert-successor-1",
      audit_event_id: "audit-successor-1",
    });

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tạo GCN điều chỉnh" }));

    await waitFor(() => expect(apiMocks.issueChangeRequestCertificateSuccessor).toHaveBeenCalledTimes(1));
    expect(apiMocks.issueChangeRequestCertificateSuccessor).toHaveBeenCalledWith(
      "change-1",
      {
        expected_version: 4,
        source_affected_artifact_id: "affected-cert-1",
      },
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.issueChangeRequestCertificateSuccessor).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("issues an adjusted DDKD from backend successor readiness and refreshes authoritative workspaces", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.issueChangeRequestBusinessEligibilitySuccessor.mockResolvedValue({
      change_request_id: "change-1",
      row_version: 5,
      state: "under_review",
      source_affected_artifact_id: "affected-dkkd-1",
      issued_artifact_link_id: "issued-dkkd-1",
      business_eligibility_certificate_id: "dkkd-successor-1",
      audit_event_id: "audit-dkkd-successor-1",
    });

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tạo GCN ĐĐK điều chỉnh" }));

    await waitFor(() => expect(apiMocks.issueChangeRequestBusinessEligibilitySuccessor).toHaveBeenCalledTimes(1));
    expect(apiMocks.issueChangeRequestBusinessEligibilitySuccessor).toHaveBeenCalledWith(
      "change-1",
      {
        expected_version: 4,
        source_affected_artifact_id: "affected-dkkd-1",
      },
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.issueChangeRequestBusinessEligibilitySuccessor).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("promotes issued GxP and DDKD successors with artifact-owned tokens and refreshes authoritative workspaces", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.promoteGxpCertificateCurrent.mockResolvedValue(null);
    apiMocks.promoteBusinessEligibilityCurrent.mockResolvedValue(null);

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Đặt làm chứng nhận hiện hành" }));

    await waitFor(() => expect(apiMocks.promoteGxpCertificateCurrent).toHaveBeenCalledTimes(1));
    expect(apiMocks.promoteGxpCertificateCurrent).toHaveBeenCalledWith(
      "cert-successor-1",
      11,
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.promoteGxpCertificateCurrent).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Đặt làm GCN đủ điều kiện hiện hành" }));

    await waitFor(() => expect(apiMocks.promoteBusinessEligibilityCurrent).toHaveBeenCalledTimes(1));
    expect(apiMocks.promoteBusinessEligibilityCurrent).toHaveBeenCalledWith(
      "dkkd-successor-1",
      13,
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(3));
    expect(apiMocks.promoteBusinessEligibilityCurrent).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("edits an issued GxP successor with its artifact-owned token and refreshes authoritative workspaces", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.getGxpCertificateDetail.mockResolvedValue({
      certificate_id: "cert-successor-1",
      site_id: "site-1",
      row_version: 11,
      certificate_number: "GMP-DRAFT",
      issue_date: null,
      expiry_date: null,
      scopes: [],
    });
    apiMocks.upsertGxpCertificateLatestVersion.mockResolvedValue(null);

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cập nhật chứng nhận" }));

    await waitFor(() => expect(apiMocks.getGxpCertificateDetail).toHaveBeenCalledWith(
      "cert-successor-1",
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    ));
    const dialog = await screen.findByRole("dialog", { name: "Sửa giấy chứng nhận GxP" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Số GCN" }), {
      target: { value: "GMP-ADJUSTED" },
    });
    fireEvent.change(within(dialog).getByLabelText("Ngày cấp"), {
      target: { value: "2026-10-05" },
    });
    fireEvent.change(within(dialog).getByLabelText("Ngày hết hạn"), {
      target: { value: "2029-10-05" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() => expect(apiMocks.upsertGxpCertificateLatestVersion).toHaveBeenCalledTimes(1));
    expect(apiMocks.upsertGxpCertificateLatestVersion).toHaveBeenCalledWith(
      "cert-successor-1",
      {
        expected_version: 11,
        certificate_number: "GMP-ADJUSTED",
        issue_date: "2026-10-05",
        expiry_date: "2029-10-05",
        scopes: [],
        reason: null,
      },
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.upsertGxpCertificateLatestVersion).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("edits an issued DDKD successor with its artifact-owned token and site GxP basis", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.getBusinessEligibilityDetail.mockResolvedValue({
      business_eligibility_certificate_id: "dkkd-successor-1",
      row_version: 13,
      site_id: "site-1",
      company_id: "company-1",
      latest_flag: false,
      certificate_number: "DDKD-DRAFT",
      issued_on: "2026-10-01",
      expires_on: "2029-10-01",
      notes: "Draft notes",
      decision_reference: null,
      issuance_sequence_text: "2",
      issuance_history_text: null,
      company_name: "Công ty A",
      company_legal_address: null,
      facility_name: "Nhà máy A",
      address: null,
      professional_responsible_person_name: "Responsible Person",
      quality_assurance_person_name: null,
      professional_qualification_text: null,
      professional_license_number: null,
      professional_license_issued_on: null,
      professional_license_issuer: null,
      responsible_license_issued_on: null,
      responsible_license_issuer: null,
      business_activity_text: null,
      current_status_text: null,
      handled_by_name: null,
      application_dossier_reference: null,
      replaces_certificate_number: null,
      replaced_by_certificate_number: null,
      linked_gxp_certificates: [{
        certificate_id: "basis-cert-1",
        certificate_type: "GMP",
        line_code: "A",
        certificate_number: "GMP-001",
        issue_date: "2026-09-01",
        link_role: "source_certificate",
      }],
      action_readiness: [],
    });
    apiMocks.listSiteGxpCertificates.mockResolvedValue({
      items: [{
        certificate_id: "basis-cert-1",
        site_id: "site-1",
        case_id: "case-basis",
        certificate_type: "GMP",
        line_code: "A",
        production_line_id: "line-1",
        production_line_code: "A",
        production_line_identity_state: "canonical",
        context_match_kind: "exact_line",
        latest_flag: true,
        certificate_number: "GMP-001",
        issue_date: "2026-09-01",
        expiry_date: "2029-09-01",
        applicable_standard: "WHO-GMP",
        issuing_authority: null,
        status: "active",
      }],
    });
    apiMocks.upsertBusinessEligibilityLatestVersion.mockResolvedValue(null);

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cập nhật GCN đủ điều kiện" }));

    await waitFor(() => expect(apiMocks.getBusinessEligibilityDetail).toHaveBeenCalledWith(
      "dkkd-successor-1",
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    ));
    expect(apiMocks.listSiteGxpCertificates).toHaveBeenCalledWith(
      "site-1",
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
      null,
      null,
      null,
    );
    const dialog = await screen.findByRole("dialog", { name: "Cập nhật GCN đủ điều kiện" });
    fireEvent.change(
      within(dialog).getByRole("combobox", { name: /Vai trò căn cứ GMP A · GMP-001/ }),
      { target: { value: "replacement_certificate" } },
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() => expect(apiMocks.upsertBusinessEligibilityLatestVersion).toHaveBeenCalledTimes(1));
    expect(apiMocks.upsertBusinessEligibilityLatestVersion).toHaveBeenCalledWith(
      "dkkd-successor-1",
      {
        expected_version: 13,
        certificate_number: "DDKD-DRAFT",
        issued_on: "2026-10-01",
        expires_on: "2029-10-01",
        professional_responsible_person_name: "Responsible Person",
        notes: "Draft notes",
        linked_certificates: [{
          certificate_id: "basis-cert-1",
          link_role: "replacement_certificate",
        }],
        reason: null,
      },
      expect.objectContaining({ username: "operator.local" }),
      true,
      null,
    );
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.upsertBusinessEligibilityLatestVersion).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
  });

  it("refreshes ChangeRequest state after a stale issued-GxP edit without retrying the mutation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.getGxpCertificateDetail.mockResolvedValue({
      certificate_id: "cert-successor-1",
      site_id: "site-1",
      row_version: 11,
      certificate_number: "GMP-DRAFT",
      issue_date: null,
      expiry_date: null,
      scopes: [],
    });
    apiMocks.upsertGxpCertificateLatestVersion.mockRejectedValue(
      Object.assign(new Error("Stale certificate update."), { status: 409 }),
    );

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cập nhật chứng nhận" }));
    const dialog = await screen.findByRole("dialog", { name: "Sửa giấy chứng nhận GxP" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() => expect(apiMocks.upsertGxpCertificateLatestVersion).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.upsertGxpCertificateLatestVersion).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog", { name: "Sửa giấy chứng nhận GxP" })).not.toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent("Stale certificate update.");
  });

  it.each(["old-first", "new-first", "old-409", "old-network", "new-409"] as const)("keeps Change Request loading and results owned by the current generation (%s)", async order => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    let resolveOld!: (value: ReturnType<typeof buildChangeRequestWorkspace>) => void;
    let rejectOld!: (error: Error) => void;
    let resolveNew!: (value: ReturnType<typeof buildChangeRequestWorkspace>) => void;
    let rejectNew!: (error: Error) => void;
    apiMocks.getChangeRequestWorkspace.mockImplementationOnce(() => new Promise((resolve, reject) => { resolveOld = resolve; rejectOld = reject; }))
      .mockImplementationOnce(() => new Promise((resolve, reject) => { resolveNew = resolve; rejectNew = reject; }));
    const { container } = renderApp(["/search"]);
    await screen.findByText("HS-001");
    const row = () => within(container.querySelector(".history-panel") as HTMLElement);
    fireEvent.click(row().getByText("Thay đổi"));
    await screen.findByText("Đang tải workspace thay đổi");
    fireEvent.click(row().getByText("Định kỳ"));
    await screen.findByText("HS-001");
    fireEvent.click(row().getByText("Thay đổi"));
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Đang tải workspace thay đổi")).toBeInTheDocument();
    if (order === "new-first") {
      await act(async () => resolveNew(buildChangeRequestWorkspace({ description: "New generation" })));
      await screen.findByText("New generation");
      await act(async () => resolveOld(buildChangeRequestWorkspace({ description: "Old generation" })));
      expect(screen.getByText("New generation")).toBeInTheDocument();
    } else {
      await act(async () => {
        if (order === "old-409") rejectOld(buildApiError("Old conflict", 409));
        else if (order === "old-network") rejectOld(new Error("Old network failure"));
        else resolveOld(buildChangeRequestWorkspace({ description: "Old generation" }));
      });
      expect(screen.getByText("Đang tải workspace thay đổi")).toBeInTheDocument();
      expect(screen.queryByText("Old generation")).not.toBeInTheDocument();
      expect(screen.queryByText(/Old conflict|Old network failure/)).not.toBeInTheDocument();
      if (order === "new-409") {
        await act(async () => rejectNew(buildApiError("Current conflict", 409)));
        expect(await screen.findByText("Current conflict")).toBeInTheDocument();
      } else {
        await act(async () => resolveNew(buildChangeRequestWorkspace({ description: "New generation" })));
        await screen.findByText("New generation");
      }
    }
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2);
    expect(apiMocks.updateChangeRequest).not.toHaveBeenCalled();
  });

  it.each((["success", "conflict"] as const).flatMap(outcome => [false, true].map(returnToChange => ({ outcome, returnToChange }))))("does not refresh replaced Change Request after navigation ($outcome, return $returnToChange)", async ({ outcome, returnToChange }) => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    let resolve!: (value: unknown) => void;
    let reject!: (error: Error) => void;
    apiMocks.updateChangeRequest.mockImplementation(() => new Promise((yes, no) => { resolve = yes; reject = no; }));
    const { container } = renderApp(["/search"]);
    await screen.findByText("HS-001");
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    await screen.findByText("Điều chỉnh địa chỉ kho bảo quản");
    fireEvent.click(screen.getByRole("button", { name: "Sửa đề nghị" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Phạm vi thay đổi" }), { target: { value: "A draft" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu đề nghị" }));
    expect(apiMocks.updateChangeRequest).toHaveBeenCalledOnce();
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Định kỳ"));
    await screen.findByText("HS-001");
    if (returnToChange) {
      fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
      await screen.findByText("Điều chỉnh địa chỉ kho bảo quản");
      fireEvent.click(screen.getByRole("button", { name: "Sửa đề nghị" }));
      fireEvent.change(screen.getByRole("textbox", { name: "Phạm vi thay đổi" }), { target: { value: "New A draft" } });
    }
    const changeReads = apiMocks.getChangeRequestWorkspace.mock.calls.length;
    const facilityReads = apiMocks.getFacilityWorkspace.mock.calls.length;
    await act(async () => { if (outcome === "success") resolve({}); else reject(buildApiError("Old conflict", 409)); });
    expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(changeReads);
    expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(facilityReads);
    if (returnToChange) expect(screen.getByRole("textbox", { name: "Phạm vi thay đổi" })).toHaveValue("New A draft");
    else expect(screen.getByText("HS-001")).toBeInTheDocument();
    expect(apiMocks.updateChangeRequest).toHaveBeenCalledOnce();
  });

  it("refreshes change-request and facility workspaces once after a stale 409 without retrying mutation", async () => {
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));
    apiMocks.searchFacilities.mockResolvedValue({ items: [buildSearchResult()], total_count: 1, offset: 0, limit: 100 });
    apiMocks.getFacilityWorkspace.mockResolvedValue(buildWorkspace());
    apiMocks.getCaseWorkspace.mockResolvedValue(buildCaseWorkspace());
    apiMocks.getChangeRequestWorkspace.mockResolvedValue(buildChangeRequestWorkspace());
    apiMocks.updateChangeRequest.mockRejectedValue(Object.assign(new Error("Stale change_request update."), { status: 409 }));

    const { container } = renderApp(["/search"]);
    await waitFor(() => expect(container.querySelector(".history-table")).not.toBeNull());
    await waitFor(() => expect(apiMocks.getCaseWorkspace).toHaveBeenCalledTimes(1));
    fireEvent.click(within(container.querySelector(".history-panel") as HTMLElement).getByText("Thay đổi"));
    expect(await screen.findByText("Điều chỉnh địa chỉ kho bảo quản")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sửa đề nghị" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Phạm vi thay đổi" }), { target: { value: "Đổi địa chỉ mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu đề nghị" }));

    await waitFor(() => expect(apiMocks.updateChangeRequest).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(apiMocks.getChangeRequestWorkspace).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getFacilityWorkspace).toHaveBeenCalledTimes(2));
    expect(apiMocks.updateChangeRequest).toHaveBeenCalledTimes(1);
    expect(apiMocks.searchFacilities).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("alert")).toHaveTextContent("Stale change_request update.");
    expect(container.querySelector(".history-table tbody tr.selected")).not.toBeNull();
  });


  it("keeps a validated certificate report return available in the direct GxP facility workspace", async () => {
    const reportReturn = "/reports?report=certificates&gxp_type=GMP&expiry_days=30&q=site";
    apiMocks.getAppStatus.mockResolvedValue(buildStatus("header_stub", null));

    renderApp([{ pathname: "/search", search: "?facility_tab=Giấy%20chứng%20nhận%20GxP", state: { certificateReportReturn: reportReturn } }]);

    expect(await screen.findByRole("link", { name: "Mở lại báo cáo GCN (tab mới)" })).toHaveAttribute("href", reportReturn);
  });

});
