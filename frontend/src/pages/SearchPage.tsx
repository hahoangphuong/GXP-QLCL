import { CaseFieldMutationRecoveryError, runCaseFieldMutation } from "../features/search/caseFieldMutationRecovery";
import { raiseGxpCertificateVersionWriteFailure, raiseGxpCertificatePromotionFailure } from "../features/search/gxpCertificateVersionWriteRecovery";
import { raiseBusinessEligibilityWriteFailure } from "../features/search/businessEligibilityWriteRecovery";
import { assertGxpCertificateMutationReadback, assertEligibilityCertificateMutationReadback } from "../features/search/certificateMutationReadback";
import { usePersistedCertificateHistory } from "../features/search/usePersistedCertificateHistory";
import { CaseDraftSession, useCaseCommandRegistry, useFacilityCommandRegistry } from "../features/search/CaseDraftSession";
import { ApprovalMutationContext, ApprovalMutationRecoveryError, runApprovalMutation, type ApprovalSubmittedCommand } from "../features/search/approvalMutationRecovery";
import { startTransition, useCallback, useDeferredValue, useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router-dom";

import type { ApiAccess } from "../App";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { ActionCard } from "../features/search/ActionCard";
import { CompanySiteCreationDialog } from "../features/search/CompanySiteCreationDialog";
import { PhysicalLineCreationDialog } from "../features/search/PhysicalLineCreationDialog";
import { InitialCaseCreationDialog } from "../features/search/InitialCaseCreationDialog";
import { QdKtCaseReadinessPanel } from "../features/search/QdKtCaseReadinessPanel";
import { FacilityTable } from "../features/search/FacilityTable";
import { caseWorkflowQueue } from "../features/search/caseNavigation";
import { resolveDocumentWorkspace } from "../features/documents/documentNavigation";
import { caseReportReturn } from "../features/reports/caseReportUrl";
import { reportReturnLocation } from "../features/reports/reportReturnLocation";
import { FacilityHistoryPane } from "../features/search/FacilityHistoryPane";
import { ReassessmentDialog } from "../features/search/ReassessmentDialog";
import { FacilityWorkspaceTabs } from "../features/search/FacilityWorkspaceTabs";
import { ProfileCorrectionActions, type ProfileDrafts, type ProfileReadback } from "../features/search/ProfileCorrection";
import { useBusinessEligibilitySourceEvidence } from "../features/search/useBusinessEligibilitySourceEvidence";
import { useCertificateDocumentMetadata } from "../features/search/useCertificateDocumentMetadata";
import { DEFAULT_FACILITY_TAB, resolveFacilityTab } from "../features/search/facilityTabs";
import {
  assessCapaCycle,
  createCapaCycle,
  createInspectionCase,
  createChangeRequest,
  createChangeRequestDetail,
  issueChangeRequestBusinessEligibilitySuccessor,
  issueChangeRequestCertificateSuccessor,
  updateChangeRequest,
  updateChangeRequestDetail,
  upsertChangeApproval,
  transitionChangeRequest,
  getBusinessEligibilityDetail,
  issueBusinessEligibility,
  promoteBusinessEligibilityCurrent,
  upsertBusinessEligibilityLatestVersion,
  getCaseWorkspace,
  getInspectionFolder,
  getChangeRequestWorkspace,
  getDocumentDetail,
  getCaseInspectionPlanRuntimeReadiness,
  openCapaCycleDocumentCurrentContent,
  openCaseDocumentCurrentContent,
  openApprovalSubmissionDocumentCurrentContent,
  renderCaseInspectionPlan,
  getFacilityWorkspace,
  getGxpCertificateDetail,
  issueGxpCertificate,
  getCaseNonissuanceDecision,
  recordCaseNonissuanceDecision,
  listSiteBusinessEligibilityCertificates,
  listSiteGxpCertificates,
  promoteGxpCertificateCurrent,
  upsertGxpCertificateLatestVersion,
  searchFacilities,
  submitCapaCycle,
  upsertCaseApplication,
  upsertCaseAssessment,
  updateCapaCycle,
  upsertInspectionOutcome,
  upsertInspectionPeriodSegments,
  createInspectionApprovalSubmission,
  completeInspectionApprovalSubmission,
  bindApprovalSubmissionDocument,
  readApprovalSubmissionDocuments,
  transitionCase,
  finalizeInspectionOutcome,
  upsertInspectionPlan,
  upsertInspectionTeam,
  listInspectionTeamIdentityOptions,
  upsertEvaluationScope,
} from "../lib/api";
import type {
  BusinessEligibilityDetail,
  BusinessEligibilityIssueActionReadiness,
  BusinessEligibilityIssueRequest,
  BusinessEligibilityLatestVersionUpsertRequest,
  BusinessEligibilityListItem,
  CapaCycleAssessRequest,
  CapaCycleCreateRequest,
  CapaCycleSubmitRequest,
  CapaCycleUpdateRequest,
  CaseApplicationUpsertRequest,
  CaseAssessmentUpsertRequest,
  CaseInspectionPlanReadinessState,
  CaseWorkspace,
  ChangeRequestWorkspace,
  ChangeApprovalUpsertRequest,
  ChangeRequestCreateRequest,
  ChangeRequestBusinessEligibilitySuccessorIssueRequest,
  ChangeRequestCertificateSuccessorIssueRequest,
  ChangeRequestDetailCreateRequest,
  ChangeRequestDetailUpdateRequest,
  ChangeRequestTransitionRequest,
  ChangeRequestUpdateRequest,
  ContextualDocumentAction,
  DocumentDetail,
  FacilitySearchResult,
  FacilityWorkspace,
  GxpCertificateDetail,
  GxpCertificateListItem,
  CertificateLatestVersionUpsertRequest,
  CertificateIssueRequest,
  InspectionOutcomeUpsertRequest,
  InspectionFinalEvaluationRequest,
  InspectionPlanUpsertRequest,
  InspectionTeamIdentityOption,
  InspectionTeamUpsertRequest,
  EvaluationScopeUpsertRequest,
} from "../types";

const DEFAULT_EVENT_TAB = "Hồ sơ";
const RESULT_PAGE_SIZE = 100;
const GXP_FILTER_OPTIONS = new Set(["GMP", "GLP", "GMPbb"]);

type PendingDeepLink = {
  resultKey: string | null;
  requestedGxpType: string | null;
  historyId: string | null;
  siteId: string | null;
  contextGxp: string | null;
  productionLineId: string | null;
  lineCode: string | null;
};

type ResolutionState = "none" | "pending" | "resolved" | "not_found";

function inspectionPlanReadinessError(error: unknown): string {
  const status = (error as { status?: number } | null)?.status;
  const prefix = status === 401 ? "Phiên đăng nhập không còn hợp lệ."
    : status === 403 ? "Bạn không có quyền kiểm tra khả năng tạo Kế hoạch kiểm tra."
      : status === 404 ? "Hồ sơ không còn tồn tại trong ngữ cảnh hiện tại."
        : status === 409 ? "Dữ liệu Kế hoạch kiểm tra đang xung đột."
          : status === 422 ? "Ngữ cảnh Kế hoạch kiểm tra chưa hợp lệ."
            : "Không kiểm tra được khả năng tạo Kế hoạch kiểm tra.";
  return `${prefix}${error instanceof Error ? ` ${error.message}` : ""}`;
}

function normalizeLineHint(value: string | null): string | null {
  const normalized = value?.trim() ?? "";
  return normalized || null;
}

function readPendingDeepLink(params: URLSearchParams): PendingDeepLink {
  return {
    resultKey: params.get("result_key"),
    requestedGxpType: params.get("gxp_type"),
    historyId: params.get("history_id"),
    siteId: params.get("site_id"),
    contextGxp: params.get("context_gxp"),
    productionLineId: params.get("production_line_id"),
    lineCode: normalizeLineHint(params.get("line_code")),
  };
}

function hasExplicitResultIdentity(pending: PendingDeepLink): boolean {
  return pending.resultKey !== null
    || pending.siteId !== null
    || pending.contextGxp !== null
    || pending.productionLineId !== null
    || pending.lineCode !== null;
}

function normalizeExplicitGxpHint(value: string | null): string | null {
  return value && GXP_FILTER_OPTIONS.has(value) ? value : null;
}

function hasInvalidOrContradictoryTargetGxpHints(pending: PendingDeepLink): boolean {
  const requestedGxpType = normalizeExplicitGxpHint(pending.requestedGxpType);
  const contextGxp = normalizeExplicitGxpHint(pending.contextGxp);
  return (pending.requestedGxpType !== null && requestedGxpType === null)
    || (pending.contextGxp !== null && contextGxp === null)
    || (requestedGxpType !== null && contextGxp !== null && requestedGxpType !== contextGxp);
}

function targetGxpConstraint(pending: PendingDeepLink): string | null {
  return normalizeExplicitGxpHint(pending.requestedGxpType)
    ?? normalizeExplicitGxpHint(pending.contextGxp);
}

function initialResolutionState(pending: PendingDeepLink): ResolutionState {
  return hasExplicitResultIdentity(pending) ? "pending" : "none";
}

function matchesDeclaredTargetHints(row: FacilitySearchResult, pending: PendingDeepLink): boolean {
  // All supplied identity hints must agree with the explicit result, not just result_key.
  if (pending.siteId !== null && row.site_id !== pending.siteId) return false;
  const targetGxp = targetGxpConstraint(pending);
  if (targetGxp && row.gxp_type !== targetGxp) return false;
  if (pending.productionLineId !== null && row.production_line_id !== pending.productionLineId) return false;
  if (pending.lineCode !== null && normalizeLineHint(row.line_code) !== pending.lineCode) return false;
  return true;
}

function matchesCompatibilityHints(row: FacilitySearchResult, pending: PendingDeepLink): boolean {
  if (!matchesDeclaredTargetHints(row, pending)) return false;
  if (pending.productionLineId !== null) return true;
  if (pending.lineCode !== null) return row.production_line_identity_state === "legacy_unlinked";
  return Boolean(pending.siteId && pending.contextGxp && row.production_line_identity_state === "facility_wide");
}

function normalizeGxpSelection(value: string | null): string {
  return value && GXP_FILTER_OPTIONS.has(value) ? value : "GMP";
}

function initialGxpSelection(params: URLSearchParams): string {
  const pending = readPendingDeepLink(params);
  return normalizeGxpSelection(
    normalizeExplicitGxpHint(pending.requestedGxpType)
      ?? normalizeExplicitGxpHint(pending.contextGxp),
  );
}

function appendUniqueResults(current: FacilitySearchResult[], incoming: FacilitySearchResult[]) {
  const seen = new Set(current.map((item) => item.result_key));
  const next = [...current];
  for (const item of incoming) {
    if (seen.has(item.result_key)) {
      continue;
    }
    seen.add(item.result_key);
    next.push(item);
  }
  return next;
}

function resolveSelectedRemediationCycleId(
  caseWorkspace: CaseWorkspace | null,
  preferredCycleId: string | null,
): string | null {
  if (!caseWorkspace) {
    return null;
  }
  return preferredCycleId && caseWorkspace.remediation.cycles.some((cycle) => cycle.capa_cycle_id === preferredCycleId)
    ? preferredCycleId
    : caseWorkspace.remediation.cycles.at(-1)?.capa_cycle_id ?? null;
}

// The request identity, status and payload are one atomic record. Display keys
// alone cannot distinguish canonical UUIDs, legacy-unlinked and facility-wide.
type WorkspaceRequest = {
  context: string;
  requestId: number;
} & (
  | { status: "loading"; previous?: FacilityWorkspace }
  | { status: "ready"; data: FacilityWorkspace }
  | { status: "error"; error: string; previous?: FacilityWorkspace }
);

type SearchResultsRequest = {
  context: string;
  requestId: number;
  items: FacilitySearchResult[];
  totalCount: number;
  quarantinedHistoricalCertificateLegacyIds?: number[];
} & (
  | { status: "loading" }
  | { status: "ready" }
  | { status: "error"; error: string }
);

type SearchPageRequest = {
  context: string;
  offset: number;
};

type ResolvedDeepLinkResult = {
  accessGeneration: number;
  result: FacilitySearchResult;
};

function facilityContextIdentity(result: FacilitySearchResult): string {
  return JSON.stringify([
    result.result_key, result.site_id, result.gxp_type, result.result_grain,
    result.production_line_identity_state, result.production_line_id ?? null,
    result.line_code ?? null,
  ]);
}

export function SearchPage({
  access,
  statusError,
  profileDrafts,
}: {
  access: ApiAccess;
  statusError: string | null;
  profileDrafts?: ProfileDrafts;
}) {
  const { auth, useStubAuth, bearerToken, canLoadSecureApi, accessGeneration } = access;
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const returnQueue = caseWorkflowQueue(searchParams.get("return_queue"));
  const location = useLocation();
  const returnHint = caseReportReturn(location.state);
  const reportReturn = returnHint?.startsWith("/workflow?") && new URLSearchParams(returnHint.slice("/workflow?".length)).get("queue") !== returnQueue ? null : returnHint;
  const certificateReportReturn = reportReturnLocation({ reportReturn: location.state?.certificateReportReturn }, "certificates");
  const navigationType = useNavigationType();
  const urlSyncOwner = useId();
  const searchSignature = searchParams.toString();
  const [generalQuery, setGeneralQuery] = useState(searchParams.get("q") ?? "");
  const [facilityName, setFacilityName] = useState(searchParams.get("facility_name") ?? "");
  const [certificateScope, setCertificateScope] = useState(searchParams.get("certificate_scope") ?? "");
  const [gxpType, setGxpType] = useState(initialGxpSelection(searchParams));
  const [province, setProvince] = useState(searchParams.get("province") ?? "");
  const [caseStates, setCaseStates] = useState<string[]>(searchParams.getAll("case_state"));
  const [certificateState, setCertificateState] = useState(searchParams.get("certificate_state") ?? "");
  const [certificateExpiringWithinDays, setCertificateExpiringWithinDays] = useState(searchParams.get("certificate_expiring_within_days") ?? "");
  const [changeRequestStates, setChangeRequestStates] = useState<string[]>(searchParams.getAll("change_request_state"));
  const [searchPageRequest, setSearchPageRequest] = useState<SearchPageRequest>({ context: "", offset: 0 });
  const [searchEpoch, setSearchEpoch] = useState(0);
  const [masterRefreshGeneration, setMasterRefreshGeneration] = useState(0);
  const appliedMasterRefreshGeneration = useRef(0);
  const [selectedResultKey, setSelectedResultKey] = useState<string | null>(searchParams.get("result_key"));
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(searchParams.get("history_id"));
  const [pendingDeepLink, setPendingDeepLink] = useState<PendingDeepLink>(() => readPendingDeepLink(searchParams));
  const [resultResolution, setResultResolution] = useState<ResolutionState>(() => initialResolutionState(readPendingDeepLink(searchParams)));
  const [historyResolution, setHistoryResolution] = useState<ResolutionState>(() => searchParams.get("history_id") ? "pending" : "none");
  const [deepLinkError, setDeepLinkError] = useState<string | null>(null);
  const [selectedFacilityTab, setSelectedFacilityTab] = useState(() => resolveFacilityTab(searchParams.get("facility_tab")));
  const [documentHint, setDocumentHint] = useState(() => searchParams.get("document_key"));
  const documentIntent = useRef({ key: searchParams.get("document_key"), documentId: searchParams.get("document_id"), parentScope: searchParams.get("document_parent_scope"), parentId: searchParams.get("document_parent_id"), caseId: searchParams.get("history_id"), generation: canLoadSecureApi ? accessGeneration : null as number | null, pending: true, locationKey: location.key });
  const [verifiedDocumentIntent, setVerifiedDocumentIntent] = useState<{ key: string; documentId: string | null; parentScope: string; parentId: string; caseId: string; context: string; generation: number; step: string; cycleId: string | null } | null>(null);
  const [activeTab, setActiveTab] = useState(searchParams.has("document_key") ? DEFAULT_EVENT_TAB : searchParams.get("event_tab") ?? DEFAULT_EVENT_TAB);
  const workflowAccessGeneration = useRef<number | null>(canLoadSecureApi ? accessGeneration : null);
  useEffect(() => {
    const previous = workflowAccessGeneration.current;
    if (previous === null && canLoadSecureApi && documentIntent.current.pending) documentIntent.current.generation = accessGeneration;
    if (previous !== null && (!canLoadSecureApi || previous !== accessGeneration)) {
      if (returnQueue || documentIntent.current.key) setActiveTab(DEFAULT_EVENT_TAB);
      documentIntent.current.pending = false;
      setDocumentHint(null);
      setVerifiedDocumentIntent(null);
    }
    workflowAccessGeneration.current = canLoadSecureApi ? accessGeneration : null;
  }, [accessGeneration, canLoadSecureApi, returnQueue]);
  const [selectedRemediationCycleId, setSelectedRemediationCycleId] = useState<string | null>(null);
  const facilityCommandRegistry = useFacilityCommandRegistry();
  const caseCommandRegistry = useCaseCommandRegistry();
  const deferredGeneralQuery = useDeferredValue(generalQuery);
  const deferredFacilityName = useDeferredValue(facilityName);
  const deferredCertificateScope = useDeferredValue(certificateScope);

  const [searchResultsRequest, setSearchResultsRequest] = useState<SearchResultsRequest | null>(null);
  const searchRequestSequence = useRef(0);
  const searchResultsRequestRef = useRef<SearchResultsRequest | null>(null);
  // A resolved deep link owns the workspace target while the ordinary result
  // universe is reconciled to its settled GxP filter.
  const [resolvedDeepLinkResult, setResolvedDeepLinkResult] = useState<ResolvedDeepLinkResult | null>(null);
  const [workspaceRequest, setWorkspaceRequest] = useState<WorkspaceRequest | null>(null);
  const workspaceRequestSequence = useRef(0);
  const committedContextRef = useRef<string | null>(null);
  const [selectedActionKey, setSelectedActionKey] = useState<string | null>(null);
  const [applicableStandardInput, setApplicableStandardInput] = useState("");
  const [createInspectionCasePending, setCreateInspectionCasePending] = useState(false);
  // Keep the submitted standard only while an unverified create is fenced;
  // identity is access + Site/GxP/line + optional source Case, never history UI order.
  const reassessmentSubmittedDrafts = useRef(new Map<string, string>());
  const [createInspectionCaseError, setCreateInspectionCaseError] = useState<string | null>(null);
  const [reassessmentIntent, setReassessmentIntent] = useState<{
    context: string | null; historyId: string | null; sourceCaseId: string | null; sourceReference: string | null;
  } | null>(null);
  const [createChangeRequestPending, setCreateChangeRequestPending] = useState(false);
  const [createChangeRequestError, setCreateChangeRequestError] = useState<string | null>(null);
  const [createChangeRequestDraft, setCreateChangeRequestDraft] = useState({
    scopeLabel: "",
    description: "",
    submittedOn: "",
    requesterName: "",
  });
  const [selectedCaseWorkspace, setSelectedCaseWorkspace] = useState<CaseWorkspace | null>(null);
  const [caseWorkspaceLoading, setCaseWorkspaceLoading] = useState(false);
  const [caseWorkspaceError, setCaseWorkspaceError] = useState<{ historyId: string; message: string } | null>(null);
  const caseRequestSequence = useRef(0);
  const changeRequestSequence = useRef(0);
  const [inspectionPlanReadiness, setInspectionPlanReadiness] = useState<CaseInspectionPlanReadinessState | null>(null);
  const [inspectionPlanReadinessRetry, setInspectionPlanReadinessRetry] = useState(0);
  const inspectionPlanReadinessSequence = useRef(0);
  const [selectedChangeRequestWorkspace, setSelectedChangeRequestWorkspace] = useState<ChangeRequestWorkspace | null>(null);
  const [changeRequestWorkspaceLoading, setChangeRequestWorkspaceLoading] = useState(false);
  const [changeRequestWorkspaceError, setChangeRequestWorkspaceError] = useState<{ historyId: string; message: string } | null>(null);
  const [gxpCertificates, setGxpCertificates] = useState<GxpCertificateListItem[]>([]);
  const gxpCertificatesRef = useRef(gxpCertificates);
  gxpCertificatesRef.current = gxpCertificates;
  const [gxpCertificatesOwner, setGxpCertificatesOwner] = useState<string | null>(null);
  const [gxpCertificatesLoading, setGxpCertificatesLoading] = useState(false);
  const [gxpCertificatesError, setGxpCertificatesError] = useState<string | null>(null);
  const [selectedGxpCertificateIdState, setSelectedGxpCertificateId] = useState<string | null>(null);
  const [requestedGxpCertificateId, setRequestedGxpCertificateId] = useState<string | null>(() => searchParams.get("certificate_id"));
  const [selectedGxpCertificateOwner, setSelectedGxpCertificateOwner] = useState<string | null>(null);
  const [gxpCertificateDetail, setGxpCertificateDetail] = useState<GxpCertificateDetail | null>(null);
  const [gxpCertificateDetailOwner, setGxpCertificateDetailOwner] = useState<string | null>(null);
  const [gxpCertificateDetailLoading, setGxpCertificateDetailLoading] = useState(false);
  const [gxpCertificateDetailFailure, setGxpCertificateDetailFailure] = useState<{ owner: string; message: string } | null>(null);
  const [gxpCertificatePromotionPending, setGxpCertificatePromotionPending] = useState(false);
  const [gxpPromotionOwner, setGxpPromotionOwner] = useState<string | null>(null);
  const [gxpPromotionFailure, setGxpPromotionFailure] = useState<{ owner: string; message: string } | null>(null);
  const [eligibilityCertificates, setEligibilityCertificates] = useState<BusinessEligibilityListItem[]>([]);
  const [eligibilityCertificatesOwner, setEligibilityCertificatesOwner] = useState<string | null>(null);
  const [eligibilityCertificatesLoading, setEligibilityCertificatesLoading] = useState(false);
  const [eligibilityCertificatesError, setEligibilityCertificatesError] = useState<string | null>(null);
  const [selectedEligibilityCertificateIdState, setSelectedEligibilityCertificateId] = useState<string | null>(null);
  const [selectedEligibilityCertificateOwner, setSelectedEligibilityCertificateOwner] = useState<string | null>(null);
  const [eligibilityCertificateDetail, setEligibilityCertificateDetail] = useState<BusinessEligibilityDetail | null>(null);
  const [eligibilityCertificateDetailOwner, setEligibilityCertificateDetailOwner] = useState<string | null>(null);
  const [eligibilityCertificateDetailLoading, setEligibilityCertificateDetailLoading] = useState(false);
  const [eligibilityCertificateDetailFailure, setEligibilityCertificateDetailFailure] = useState<{ owner: string; message: string } | null>(null);
  const [eligibilityIssueReadiness, setEligibilityIssueReadiness] = useState<BusinessEligibilityIssueActionReadiness | null>(null);
  const [eligibilityBasisCertificates, setEligibilityBasisCertificates] = useState<GxpCertificateListItem[]>([]);
  const [eligibilityBasisOwner, setEligibilityBasisOwner] = useState<string | null>(null);
  const [eligibilityBasisLoading, setEligibilityBasisLoading] = useState(false);
  const [eligibilityBasisError, setEligibilityBasisError] = useState<string | null>(null);
  const [eligibilityPromotionPending, setEligibilityPromotionPending] = useState(false);
  const [eligibilityPromotionOwner, setEligibilityPromotionOwner] = useState<string | null>(null);
  const [eligibilityPromotionFailure, setEligibilityPromotionFailure] = useState<{ owner: string; message: string } | null>(null);
  const gxpListRequestSequence = useRef(0);
  const gxpDetailRequestSequence = useRef(0);
  const eligibilityListRequestSequence = useRef(0);
  const eligibilityDetailRequestSequence = useRef(0);
  const eligibilityBasisRequestSequence = useRef(0);
  const certificateOwnerRef = useRef<{ gxpList: string | null; eligibilityList: string | null }>({ gxpList: null, eligibilityList: null });
  const certificatePromotionsInFlight = useRef(new Set<string>());
  const committedAccessGenerationRef = useRef(accessGeneration);
  const accessTransitionPending = committedAccessGenerationRef.current !== accessGeneration;
  const reassessmentTriggerRef = useRef<HTMLButtonElement | null>(null);
  const [hydratedSearchSignature, setHydratedSearchSignature] = useState(searchSignature);
  const didHydrateInitialUrlRef = useRef(false);
  const latestSearchSignatureRef = useRef(searchSignature);
  const latestLocationKeyRef = useRef(location.key);
  const certificateSelectionRef = useRef({
    gxpGeneration: 0,
    eligibilityGeneration: 0,
    gxp: selectedGxpCertificateIdState,
    gxpOwner: selectedGxpCertificateOwner,
    eligibility: selectedEligibilityCertificateIdState,
    eligibilityOwner: selectedEligibilityCertificateOwner,
  });
  useLayoutEffect(() => {
    const previous = certificateSelectionRef.current;
    // UUID equality alone cannot identify the new A after A -> B -> A.
    if (previous.gxp !== selectedGxpCertificateIdState || previous.gxpOwner !== selectedGxpCertificateOwner) {
      setGxpCertificatePromotionPending(false);
      setGxpPromotionFailure(null);
    }
    if (previous.eligibility !== selectedEligibilityCertificateIdState || previous.eligibilityOwner !== selectedEligibilityCertificateOwner) {
      setEligibilityPromotionPending(false);
      setEligibilityPromotionFailure(null);
    }
    certificateSelectionRef.current = {
      gxpGeneration: previous.gxpGeneration + Number(previous.gxp !== selectedGxpCertificateIdState || previous.gxpOwner !== selectedGxpCertificateOwner),
      eligibilityGeneration: previous.eligibilityGeneration + Number(previous.eligibility !== selectedEligibilityCertificateIdState || previous.eligibilityOwner !== selectedEligibilityCertificateOwner),
      gxp: selectedGxpCertificateIdState,
      gxpOwner: selectedGxpCertificateOwner,
      eligibility: selectedEligibilityCertificateIdState,
      eligibilityOwner: selectedEligibilityCertificateOwner,
    };
  }, [selectedEligibilityCertificateIdState, selectedEligibilityCertificateOwner, selectedGxpCertificateIdState, selectedGxpCertificateOwner]);
  latestSearchSignatureRef.current = searchSignature;
  latestLocationKeyRef.current = location.key;

  useLayoutEffect(() => {
    committedAccessGenerationRef.current = accessGeneration;
  }, [accessGeneration]);

  useLayoutEffect(() => {
    searchResultsRequestRef.current = searchResultsRequest;
  }, [searchResultsRequest]);

  const explicitTargetPending = resultResolution === "pending" && hasExplicitResultIdentity(pendingDeepLink);
  const pendingTargetGxpConstraint = targetGxpConstraint(pendingDeepLink);
  const pendingTargetGxpHintsInvalid = hasInvalidOrContradictoryTargetGxpHints(pendingDeepLink);
  // A newly created Site is a facility-wide, unclassified canonical result.
  // Do not turn the rail's visual GMP default into a false GxP constraint.
  const resolvedUnclassifiedTarget = resultResolution === "resolved"
    && resolvedDeepLinkResult?.accessGeneration === accessGeneration
    && resolvedDeepLinkResult.result.gxp_type === null;
  const searchGxpType = (explicitTargetPending || resultResolution === "not_found")
    ? pendingTargetGxpConstraint
    : resolvedUnclassifiedTarget ? null : gxpType;
  const searchContext = JSON.stringify([
    accessGeneration,
    useStubAuth,
    deferredGeneralQuery.trim(),
    deferredFacilityName.trim(),
    deferredCertificateScope.trim(),
    searchGxpType,
    province.trim(),
    caseStates,
    changeRequestStates,
    certificateState,
    certificateExpiringWithinDays,
    searchEpoch,
  ]);
  const ownedSearchRequest = canLoadSecureApi && searchResultsRequest?.context === searchContext
    ? searchResultsRequest
    : null;
  const results = ownedSearchRequest?.items ?? [];
  const resultsTotalCount = ownedSearchRequest?.totalCount ?? 0;
  const resultsLoading = canLoadSecureApi && (!ownedSearchRequest || ownedSearchRequest.status === "loading");
  const resultsError = ownedSearchRequest?.status === "error" ? ownedSearchRequest.error : null;
  const quarantinedHistoricalCertificateLegacyIds =
    ownedSearchRequest?.quarantinedHistoricalCertificateLegacyIds ?? [];
  const resultsOffset = searchPageRequest.context === searchContext ? searchPageRequest.offset : 0;
  const selectedResultFromResults = results.find((item) => item.result_key === selectedResultKey) ?? null;
  const ownedResolvedDeepLinkResult = resolvedDeepLinkResult?.accessGeneration === accessGeneration
    ? resolvedDeepLinkResult.result
    : null;
  const selectedResult = resultResolution === "resolved"
    && ownedResolvedDeepLinkResult?.result_key === selectedResultKey
    ? ownedResolvedDeepLinkResult
    : selectedResultFromResults;
  const visibleSelectedResultKey = selectedResult?.result_key ?? null;
  const selectedContext = selectedResult && canLoadSecureApi && !accessTransitionPending
    && !explicitTargetPending && resultResolution !== "not_found"
    ? JSON.stringify([accessGeneration, useStubAuth, facilityContextIdentity(selectedResult)]) : null;
  const eligibilityIssueOwner = useRef<object>({});
  useLayoutEffect(() => {
    const owner = {};
    eligibilityIssueOwner.current = owner;
    return () => { if (eligibilityIssueOwner.current === owner) eligibilityIssueOwner.current = {}; };
  }, [selectedContext, selectedFacilityTab]);
  const gxpListOwner = selectedContext && selectedFacilityTab === "Giấy chứng nhận GxP"
    ? JSON.stringify(["gxp-list", selectedContext]) : null;
  const eligibilityListOwner = selectedContext && selectedFacilityTab === "Giấy chứng nhận đủ điều kiện"
    ? JSON.stringify(["eligibility-list", selectedContext]) : null;
  const selectedGxpCertificateId = gxpListOwner && selectedGxpCertificateOwner === gxpListOwner
    ? selectedGxpCertificateIdState : null;
  const selectedEligibilityCertificateId = eligibilityListOwner && selectedEligibilityCertificateOwner === eligibilityListOwner
    ? selectedEligibilityCertificateIdState : null;
  const expectedGxpDetailOwner = gxpListOwner && selectedGxpCertificateId
    ? JSON.stringify(["gxp-detail", gxpListOwner, selectedGxpCertificateId]) : null;
  const selectedCertificateSiteId = selectedResult?.site_id ?? null;
  const selectedCertificateGxpType = selectedResult?.gxp_type ?? null;
  const expectedEligibilityDetailOwner = eligibilityListOwner && selectedEligibilityCertificateId
    ? JSON.stringify(["eligibility-detail", eligibilityListOwner, selectedEligibilityCertificateId]) : null;
  const visibleGxpCertificates = gxpListOwner && gxpCertificatesOwner === gxpListOwner ? gxpCertificates : [];
  const visibleGxpCertificatesLoading = Boolean(gxpListOwner) && (gxpCertificatesOwner !== gxpListOwner || gxpCertificatesLoading);
  const visibleGxpCertificatesError = gxpListOwner && gxpCertificatesOwner === gxpListOwner ? gxpCertificatesError : null;
  const visibleGxpCertificateDetail = expectedGxpDetailOwner && gxpCertificateDetailOwner === expectedGxpDetailOwner ? gxpCertificateDetail : null;
  const visibleGxpCertificateDetailLoading = Boolean(expectedGxpDetailOwner)
    && (gxpCertificateDetailOwner !== expectedGxpDetailOwner || gxpCertificateDetailLoading);
  const gxpCertificateDetailError = expectedGxpDetailOwner && gxpCertificateDetailFailure?.owner === expectedGxpDetailOwner
    ? gxpCertificateDetailFailure.message : null;
  const gxpCertificatePromotionError = expectedGxpDetailOwner && gxpPromotionFailure?.owner === expectedGxpDetailOwner
    ? gxpPromotionFailure.message : null;
  const visibleGxpCertificatePromotionPending = gxpPromotionOwner === expectedGxpDetailOwner && gxpCertificatePromotionPending;
  const visibleEligibilityCertificates = eligibilityListOwner && eligibilityCertificatesOwner === eligibilityListOwner ? eligibilityCertificates : [];
  const visibleEligibilityCertificatesLoading = Boolean(eligibilityListOwner)
    && (eligibilityCertificatesOwner !== eligibilityListOwner || eligibilityCertificatesLoading);
  const visibleEligibilityCertificatesError = eligibilityListOwner && eligibilityCertificatesOwner === eligibilityListOwner ? eligibilityCertificatesError : null;
  const visibleEligibilityIssueReadiness = eligibilityListOwner && eligibilityCertificatesOwner === eligibilityListOwner ? eligibilityIssueReadiness : null;
  const visibleEligibilityCertificateDetail = expectedEligibilityDetailOwner && eligibilityCertificateDetailOwner === expectedEligibilityDetailOwner
    ? eligibilityCertificateDetail : null;
  const visibleEligibilityCertificateDetailLoading = Boolean(expectedEligibilityDetailOwner)
    && (eligibilityCertificateDetailOwner !== expectedEligibilityDetailOwner || eligibilityCertificateDetailLoading);
  const eligibilityCertificateDetailError = expectedEligibilityDetailOwner && eligibilityCertificateDetailFailure?.owner === expectedEligibilityDetailOwner
    ? eligibilityCertificateDetailFailure.message : null;
  const eligibilityPromotionError = expectedEligibilityDetailOwner && eligibilityPromotionFailure?.owner === expectedEligibilityDetailOwner
    ? eligibilityPromotionFailure.message : null;
  const visibleEligibilityPromotionPending = eligibilityPromotionOwner === expectedEligibilityDetailOwner && eligibilityPromotionPending;
  const eligibilityEditAvailable = (visibleEligibilityCertificateDetail?.action_readiness ?? [])
    .some((action) => action.action_key === "edit_latest_version" && action.available);
  const eligibilityNeedsBasis = visibleEligibilityIssueReadiness?.available === true || eligibilityEditAvailable;
  const expectedEligibilityBasisOwner = eligibilityListOwner && eligibilityNeedsBasis
    ? JSON.stringify([
        "eligibility-basis", eligibilityListOwner, selectedEligibilityCertificateId,
        visibleEligibilityCertificateDetail?.row_version ?? null,
        visibleEligibilityIssueReadiness?.available ?? null,
        visibleEligibilityIssueReadiness?.reason_code ?? null,
      ])
    : null;
  const visibleEligibilityBasisCertificates = expectedEligibilityBasisOwner && eligibilityBasisOwner === expectedEligibilityBasisOwner
    ? eligibilityBasisCertificates : [];
  const visibleEligibilityBasisLoading = Boolean(expectedEligibilityBasisOwner)
    && (eligibilityBasisOwner !== expectedEligibilityBasisOwner || eligibilityBasisLoading);
  const visibleEligibilityBasisError = expectedEligibilityBasisOwner && eligibilityBasisOwner === expectedEligibilityBasisOwner ? eligibilityBasisError : null;
  useLayoutEffect(() => {
    certificateOwnerRef.current = { gxpList: gxpListOwner, eligibilityList: eligibilityListOwner };
  }, [eligibilityListOwner, gxpListOwner]);
  const ownedRequest = selectedContext && workspaceRequest?.context === selectedContext ? workspaceRequest : null;
  const ownedWorkspace = ownedRequest?.status === "ready" ? ownedRequest.data : null;
  // Every business consumer below uses this projection, including dialogs and
  // history resolution. A context switch closes visibility in the same render.
  const workspace = deepLinkError || historyResolution === "pending" ? null : ownedWorkspace;
  const workspaceLoading = Boolean(selectedResult) && (!ownedRequest || ownedRequest.status === "loading");
  const workspaceError = ownedRequest?.status === "error" ? ownedRequest.error : null;
  const gxpVersionHistory = usePersistedCertificateHistory("gxp", selectedContext, selectedGxpCertificateId,
    visibleGxpCertificateDetail?.certificate_id === selectedGxpCertificateId ? visibleGxpCertificateDetail.row_version : undefined,
    canLoadSecureApi && selectedFacilityTab === "Giấy chứng nhận GxP" && !visibleGxpCertificateDetailLoading
      && ((visibleGxpCertificateDetail?.certificate_id === selectedGxpCertificateId && visibleGxpCertificateDetail?.site_id === selectedResult?.site_id) || Boolean(gxpCertificateDetailError)),
    auth, useStubAuth, bearerToken);
  const eligibilityVersionHistory = usePersistedCertificateHistory("ddk", selectedContext, selectedEligibilityCertificateId,
    visibleEligibilityCertificateDetail?.business_eligibility_certificate_id === selectedEligibilityCertificateId ? visibleEligibilityCertificateDetail.row_version : undefined,
    canLoadSecureApi && selectedFacilityTab === "Giấy chứng nhận đủ điều kiện" && !visibleEligibilityCertificateDetailLoading
      && ((visibleEligibilityCertificateDetail?.business_eligibility_certificate_id === selectedEligibilityCertificateId && visibleEligibilityCertificateDetail?.site_id === selectedResult?.site_id) || Boolean(eligibilityCertificateDetailError)),
    auth, useStubAuth, bearerToken);
  const eligibilitySourceEvidence = useBusinessEligibilitySourceEvidence(
    selectedFacilityTab === "Giấy chứng nhận đủ điều kiện" && canLoadSecureApi
      && !visibleEligibilityCertificateDetailLoading
      && visibleEligibilityCertificateDetail?.business_eligibility_certificate_id === selectedEligibilityCertificateId
      && visibleEligibilityCertificateDetail?.site_id === selectedResult?.site_id ? selectedContext : null,
    selectedEligibilityCertificateId, auth, useStubAuth, bearerToken,
  );
  const gxpDocumentMetadata = useCertificateDocumentMetadata(
    "gxp",
    selectedFacilityTab === "Giấy chứng nhận GxP" && canLoadSecureApi
      && !visibleGxpCertificateDetailLoading
      && visibleGxpCertificateDetail?.certificate_id === selectedGxpCertificateId
      && visibleGxpCertificateDetail?.site_id === selectedResult?.site_id ? selectedContext : null,
    selectedGxpCertificateId, auth, useStubAuth, bearerToken,
  );
  const eligibilityDocumentMetadata = useCertificateDocumentMetadata(
    "ddk",
    selectedFacilityTab === "Giấy chứng nhận đủ điều kiện" && canLoadSecureApi
      && !visibleEligibilityCertificateDetailLoading
      && visibleEligibilityCertificateDetail?.business_eligibility_certificate_id === selectedEligibilityCertificateId
      && visibleEligibilityCertificateDetail?.site_id === selectedResult?.site_id ? selectedContext : null,
    selectedEligibilityCertificateId, auth, useStubAuth, bearerToken,
  );
  useLayoutEffect(() => { committedContextRef.current = selectedContext; }, [selectedContext]);

  function beginWorkspaceRequest(context: string): number | null {
    if (committedContextRef.current !== context) return null;
    const requestId = ++workspaceRequestSequence.current;
    setWorkspaceRequest((current) => ({
      context, requestId, status: "loading",
      previous: current?.context === context
        ? current.status === "ready" ? current.data : current.previous
        : undefined,
    }));
    return requestId;
  }

  function isCurrentContext(): boolean {
    return selectedContext !== null && committedContextRef.current === selectedContext;
  }

  function applyProfileReadback(record: ProfileReadback) {
    if (!selectedContext || !selectedResult || !isCurrentContext()) return;
    const siteId = selectedResult.site_id;
    if (record.kind === "site" && record.value.id !== siteId) return;
    const summaryFields = record.kind === "site"
      ? { facility_name: record.value.site_name, address: record.value.site_address, province_name: record.value.province_name }
      : { company_name: record.value.legal_name, company_legal_address: record.value.legal_address };
    const rowFields = record.kind === "site"
      ? { facility_name: record.value.site_name, province_name: record.value.province_name }
      : { company_name: record.value.legal_name };
    setWorkspaceRequest(current => current?.status === "ready" && current.context === selectedContext && current.data.summary.site_id === siteId
      ? { ...current, data: { ...current.data, summary: { ...current.data.summary, ...summaryFields } } } : current);
    setSearchResultsRequest(current => current?.context === searchContext
      ? { ...current, items: current.items.map(item => item.site_id === siteId ? { ...item, ...rowFields } : item) } : current);
  }

  function publishWorkspaceRequest(next: WorkspaceRequest) {
    if (committedContextRef.current !== next.context) return;
    setWorkspaceRequest((current) => current?.requestId === next.requestId && current.context === next.context
      ? next.status === "error" ? { ...next, previous: current.status === "ready" ? current.data : current.previous } : next
      : current);
  }

  // Retain the event request identity during a same-context refresh; previous
  // data is never exposed by the workspace projection while loading.
  const eventContext = ownedWorkspace ?? (ownedRequest && ownedRequest.status !== "ready" ? ownedRequest.previous : null);
  const selectedHistory = deepLinkError ? null : eventContext?.history.find((item) => item.id === selectedHistoryId) ?? null;
  const caseOperationOwner = useRef({ context: selectedContext, historyId: selectedHistory?.id ?? null });
  const approvalDocumentOpenIntent = useRef<object | null>(null);
  const createChangeRequestWrites = useRef(new Map<string, object>());
  const [createChangeRequestPhases, setCreateChangeRequestPhases] = useState<Record<string, "pending" | "review">>({});
  const createChangeRequestOwnerKey = selectedResult && selectedContext
    ? JSON.stringify([accessGeneration, useStubAuth, selectedResult.site_id]) : null;
  const createChangeRequestPhase = createChangeRequestOwnerKey ? createChangeRequestPhases[createChangeRequestOwnerKey] : undefined;
  const approvalWrites = useRef(new Map<string, ApprovalSubmittedCommand>());
  const [approvalPhases, setApprovalPhases] = useState<Record<string, "pending" | "review">>({});
  const approvalKey = selectedContext && selectedHistory?.source_type === "case" ? JSON.stringify([accessGeneration, useStubAuth, selectedHistory.id]) : null;
  const approvalPhase = approvalKey ? approvalPhases[approvalKey] : undefined;
  useLayoutEffect(() => {
    const current = caseOperationOwner.current;
    if (current.context !== selectedContext || current.historyId !== (selectedHistory?.id ?? null)) {
      caseOperationOwner.current = { context: selectedContext, historyId: selectedHistory?.id ?? null };
    }
  }, [selectedContext, selectedHistory?.id]);
  useLayoutEffect(() => () => {
    caseOperationOwner.current = { ...caseOperationOwner.current };
  }, []);
  function isCurrentCaseOperation(owner: typeof caseOperationOwner.current): boolean {
    return caseOperationOwner.current === owner && isCurrentContext();
  }
  function assertCaseReadbackOwner(payload: CaseWorkspace, caseId: string) {
    const summary = payload.case_summary;
    const isWorkflowTarget = (returnQueue || documentHint) && pendingDeepLink.historyId === caseId;
    if (summary.id !== caseId || !selectedResult || summary.site_id !== selectedResult.site_id
      || (selectedResult.gxp_type && summary.gxp_type !== selectedResult.gxp_type)
      || (isWorkflowTarget && (summary.production_line_id !== pendingDeepLink.productionLineId
        || (summary.production_line_code ?? null) !== pendingDeepLink.lineCode))
      || (payload.inspection.approval_submissions ?? []).some(item => item.case_id !== caseId)) {
      throw new Error("Workspace đọc lại không khớp hồ sơ đã chọn.");
    }
  }
  const documentContextRef = useRef({ context: selectedContext, historyId: selectedHistoryId, cycleId: selectedRemediationCycleId });
  useLayoutEffect(() => {
    documentContextRef.current = { context: selectedContext, historyId: selectedHistoryId, cycleId: selectedRemediationCycleId };
  }, [selectedContext, selectedHistoryId, selectedRemediationCycleId]);
  const retainedWorkspace = !deepLinkError && historyResolution !== "pending" ? eventContext : null;
  const hasMoreResults = results.length < resultsTotalCount;
  const createReassessmentAction =
    workspace?.action_readiness.find((item) => item.action_key === "create_reassessment_case") ?? null;
  const reassessmentDialogOpen = selectedActionKey === "create_reassessment_case" && selectedResult && createReassessmentAction
    && reassessmentIntent !== null && reassessmentIntent.context === selectedContext
    && reassessmentIntent.historyId === (selectedHistory?.id ?? null);
  const reassessmentOperationKey = selectedResult && reassessmentIntent ? JSON.stringify([
    "reassessment.create", accessGeneration, selectedResult.site_id, selectedContext, reassessmentIntent.sourceCaseId,
  ]) : null;
  const subscribeReassessment = useCallback((notify: () => void) => facilityCommandRegistry.subscribe(notify), [facilityCommandRegistry]);
  const reassessmentSnapshot = useCallback(
    () => reassessmentOperationKey ? facilityCommandRegistry.state(reassessmentOperationKey) : "idle",
    [facilityCommandRegistry, reassessmentOperationKey],
  );
  // An old POST may settle after A→B→A without the old owner's setState.
  // Subscribe to the scoped command registry so this visible draft still
  // switches from pending to review/released on the correct Case.
  const reassessmentPhase = useSyncExternalStore(subscribeReassessment, reassessmentSnapshot, reassessmentSnapshot);
  const createChangeRequestAction =
    workspace?.action_readiness.find((item) => item.action_key === "create_change_request") ?? null;
  const changeRequestDialogOpen =
    selectedActionKey === "create_change_request" &&
    selectedResult &&
    createChangeRequestAction?.readiness_status === "available";

  // External same-route navigation owns URL -> state. Local interaction below owns state -> URL.
  useLayoutEffect(() => {
    const signature = searchSignature;
    const params = new URLSearchParams(signature);
    // Initial state is derived from the URL. Internal REPLACE writes carry
    // their origin on that navigation, rather than in a single mutable marker
    // that another write can overwrite. POP always rehydrates Back/Forward.
    if (!didHydrateInitialUrlRef.current) {
      didHydrateInitialUrlRef.current = true;
      return;
    }
    if (navigationType === "REPLACE" && location.state?.gxpSearchUrlSyncOwner === urlSyncOwner) {
      setHydratedSearchSignature(signature);
      return;
    }
    setHydratedSearchSignature(signature);
    setGeneralQuery(params.get("q") ?? "");
    setFacilityName(params.get("facility_name") ?? "");
    setCertificateScope(params.get("certificate_scope") ?? "");
    setGxpType(initialGxpSelection(params));
    setProvince(params.get("province") ?? "");
    setCaseStates(params.getAll("case_state"));
    setChangeRequestStates(params.getAll("change_request_state"));
    setCertificateState(params.get("certificate_state") ?? "");
    setCertificateExpiringWithinDays(params.get("certificate_expiring_within_days") ?? "");
    const pending = readPendingDeepLink(params);
    setPendingDeepLink(pending);
    setResultResolution(initialResolutionState(pending));
    setResolvedDeepLinkResult(null);
    setHistoryResolution(pending.historyId ? "pending" : "none");
    setSelectedResultKey(pending.resultKey);
    setSelectedHistoryId(pending.historyId);
    setRequestedGxpCertificateId(params.get("certificate_id"));
    setSelectedFacilityTab(resolveFacilityTab(params.get("facility_tab")));
    if (!params.has("document_key")) setActiveTab(params.get("event_tab") ?? DEFAULT_EVENT_TAB);
    // Same-route navigation must not redirect an editor with an active draft.
    if (location.key !== documentIntent.current.locationKey) {
      documentIntent.current.pending = false;
      setDocumentHint(null);
      setVerifiedDocumentIntent(null);
    }
    setSearchPageRequest({ context: "", offset: 0 });
    setSearchEpoch((current) => current + 1);
    setDeepLinkError(null);
  }, [location.key, location.state, navigationType, searchSignature, urlSyncOwner]);

  function resetCertificateWorkspaceState() {
    gxpListRequestSequence.current += 1;
    gxpDetailRequestSequence.current += 1;
    eligibilityListRequestSequence.current += 1;
    eligibilityDetailRequestSequence.current += 1;
    eligibilityBasisRequestSequence.current += 1;
    setGxpCertificates([]);
    setGxpCertificatesOwner(null);
    setGxpCertificatesLoading(false);
    setGxpCertificatesError(null);
    setSelectedGxpCertificateId(null);
    setSelectedGxpCertificateOwner(null);
    setGxpCertificateDetail(null);
    setGxpCertificateDetailOwner(null);
    setGxpCertificateDetailLoading(false);
    setGxpCertificateDetailFailure(null);
    setEligibilityCertificates([]);
    setEligibilityCertificatesOwner(null);
    setEligibilityCertificatesLoading(false);
    setEligibilityCertificatesError(null);
    setSelectedEligibilityCertificateId(null);
    setSelectedEligibilityCertificateOwner(null);
    setEligibilityCertificateDetail(null);
    setEligibilityCertificateDetailOwner(null);
    setEligibilityCertificateDetailLoading(false);
    setEligibilityCertificateDetailFailure(null);
    setEligibilityIssueReadiness(null);
    setEligibilityBasisCertificates([]);
    setEligibilityBasisOwner(null);
    setEligibilityBasisLoading(false);
    setEligibilityBasisError(null);
    setEligibilityPromotionPending(false);
    setEligibilityPromotionOwner(null);
    setEligibilityPromotionFailure(null);
    setGxpCertificatePromotionPending(false);
    setGxpPromotionOwner(null);
    setGxpPromotionFailure(null);
  }

  function resetCreateInspectionCaseState() {
    setReassessmentIntent(null);
    setSelectedActionKey(null);
    setApplicableStandardInput("");
    setCreateInspectionCasePending(false);
    setCreateInspectionCaseError(null);
  }

  function resetCreateChangeRequestState() {
    setSelectedActionKey(null);
    setCreateChangeRequestPending(false);
    setCreateChangeRequestError(null);
    setCreateChangeRequestDraft({
      scopeLabel: "",
      description: "",
      submittedOn: "",
      requesterName: "",
    });
  }

  function closeChangeRequestDialog() {
    if (!createChangeRequestPending) {
      resetCreateChangeRequestState();
    }
  }

  function closeReassessmentDialog() {
    if (createInspectionCasePending || reassessmentPhase !== "idle") {
      return;
    }
    resetCreateInspectionCaseState();
    const trigger = reassessmentTriggerRef.current;
    // Restore after the dialog's focus boundary has removed background inert.
    queueMicrotask(() => {
      if (trigger?.isConnected && !trigger.disabled && !trigger.closest("[inert]")) trigger.focus();
    });
  }

  useLayoutEffect(() => {
    if (hydratedSearchSignature !== searchSignature) return;
    // Do not let an effect from a previous render overwrite a newer external navigation.
    if (latestSearchSignatureRef.current !== searchSignature) {
      return;
    }
    const nextParams = new URLSearchParams();
    if (returnQueue) nextParams.set("return_queue", returnQueue);
    if (documentHint) {
      nextParams.set("document_key", documentHint);
      if (documentIntent.current.documentId !== null) nextParams.set("document_id", documentIntent.current.documentId);
      if (documentIntent.current.parentScope) nextParams.set("document_parent_scope", documentIntent.current.parentScope);
      if (documentIntent.current.parentId) nextParams.set("document_parent_id", documentIntent.current.parentId);
    }
    if (deferredGeneralQuery.trim()) {
      nextParams.set("q", deferredGeneralQuery.trim());
    }
    if (deferredFacilityName.trim()) {
      nextParams.set("facility_name", deferredFacilityName.trim());
    }
    if (deferredCertificateScope.trim()) {
      nextParams.set("certificate_scope", deferredCertificateScope.trim());
    }
    const explicitTargetUnresolved = resultResolution !== "resolved" && hasExplicitResultIdentity(pendingDeepLink);
    if (explicitTargetUnresolved) {
      if (pendingDeepLink.requestedGxpType !== null) {
        nextParams.set("gxp_type", pendingDeepLink.requestedGxpType);
      }
    } else if (!resolvedUnclassifiedTarget) {
      nextParams.set("gxp_type", gxpType);
    }
    if (province.trim()) {
      nextParams.set("province", province.trim());
    }
    for (const value of caseStates) {
      nextParams.append("case_state", value);
    }
    for (const value of changeRequestStates) {
      nextParams.append("change_request_state", value);
    }
    if (certificateState) {
      nextParams.set("certificate_state", certificateState);
    }
    if (certificateExpiringWithinDays) {
      nextParams.set("certificate_expiring_within_days", certificateExpiringWithinDays);
    }
    const unresolvedIdentity = selectedResult && resultResolution !== "not_found"
      ? {
          resultKey: selectedResult.result_key,
          siteId: selectedResult.site_id,
          contextGxp: selectedResult.gxp_type,
          productionLineId: selectedResult.production_line_id ?? null,
          lineCode: selectedResult.line_code,
        }
      : pendingDeepLink;
    if (unresolvedIdentity.resultKey) {
      nextParams.set("result_key", unresolvedIdentity.resultKey);
    }
    if (unresolvedIdentity.siteId) {
      nextParams.set("site_id", unresolvedIdentity.siteId);
    }
    if (unresolvedIdentity.lineCode) {
      nextParams.set("line_code", unresolvedIdentity.lineCode);
    }
    if (unresolvedIdentity.productionLineId) {
      nextParams.set("production_line_id", unresolvedIdentity.productionLineId);
    }
    if (unresolvedIdentity.contextGxp) {
      nextParams.set("context_gxp", unresolvedIdentity.contextGxp);
    }
    const historyForUrl = selectedHistoryId ?? (
      historyResolution === "pending" || historyResolution === "not_found"
        ? pendingDeepLink.historyId
        : null
    );
    if (historyForUrl) {
      nextParams.set("history_id", historyForUrl);
    }
    if (requestedGxpCertificateId !== null) nextParams.set("certificate_id", requestedGxpCertificateId);
    if (selectedFacilityTab !== DEFAULT_FACILITY_TAB) {
      nextParams.set("facility_tab", selectedFacilityTab);
    }
    if (activeTab !== DEFAULT_EVENT_TAB) {
      nextParams.set("event_tab", activeTab);
    }
    const nextSignature = nextParams.toString();
    if (nextSignature !== searchSignature) {
      let cancelled = false;
      // A sibling may navigate during this commit before this layout effect
      // sees the new route. Give that navigation its render/hydration first.
      queueMicrotask(() => {
        if (cancelled || latestSearchSignatureRef.current !== searchSignature || latestLocationKeyRef.current !== location.key) return;
        setHydratedSearchSignature(nextSignature);
        setSearchParams(nextParams, { replace: true, state: { ...location.state, gxpSearchUrlSyncOwner: urlSyncOwner } });
      });
      return () => { cancelled = true; };
    }
  }, [
    activeTab,
    caseStates,
    certificateExpiringWithinDays,
    certificateState,
    changeRequestStates,
    deferredCertificateScope,
    deferredFacilityName,
    deferredGeneralQuery,
    documentHint,
    gxpType,
    province,
    selectedFacilityTab,
    selectedHistoryId,
    selectedResult,
    requestedGxpCertificateId,
    pendingDeepLink,
    historyResolution,
    hydratedSearchSignature,
    location.key,
    location.state,
    urlSyncOwner,
    resultResolution,
    returnQueue,
    searchSignature,
    setSearchParams,
  ]);

  useEffect(() => {
    if (!canLoadSecureApi) {
      searchRequestSequence.current += 1;
      setSearchResultsRequest(null);
      return;
    }
    if (explicitTargetPending && pendingTargetGxpHintsInvalid) {
      const requestId = ++searchRequestSequence.current;
      setSearchResultsRequest({ context: searchContext, requestId, status: "ready", items: [], totalCount: 0 });
      setSelectedResultKey(null);
      setSelectedHistoryId(null);
      setResolvedDeepLinkResult(null);
      setWorkspaceRequest(null);
      resetCertificateWorkspaceState();
      setResultResolution("not_found");
      setDeepLinkError("Các ràng buộc GxP trong liên kết không hợp lệ hoặc mâu thuẫn.");
      return;
    }
    const isFirstPage = resultsOffset === 0;
    const requestId = ++searchRequestSequence.current;
    const previousRequest = searchResultsRequestRef.current;
    // A verified Case transition invalidates the master *search*, not the
    // selected Case/Facility workspace. Preserve filters, loaded page depth,
    // selection and unsaved editors while replacing the rows from the API.
    const canonicalRefresh = appliedMasterRefreshGeneration.current !== masterRefreshGeneration;
    appliedMasterRefreshGeneration.current = masterRefreshGeneration;
    const refreshOwner = caseOperationOwner.current;
    const refreshOwnerIsCurrent = () => !canonicalRefresh || isCurrentCaseOperation(refreshOwner);
    const keepOwnedRows = previousRequest?.context === searchContext && (canonicalRefresh || !isFirstPage);
    const baseResults = keepOwnedRows ? previousRequest.items : [];
    const baseTotalCount = keepOwnedRows ? previousRequest.totalCount : 0;
    let cancelled = false;
    setSearchResultsRequest({
      context: searchContext,
      requestId,
      status: "loading",
      items: baseResults,
      totalCount: baseTotalCount,
    });
    const searchQuery = {
        q: deferredGeneralQuery.trim() || undefined,
        facility_name: deferredFacilityName.trim() || undefined,
        certificate_scope: deferredCertificateScope.trim() || undefined,
        gxp_type: searchGxpType,
        province: province.trim() || undefined,
        case_state: caseStates,
        change_request_state: changeRequestStates,
        certificate_state: certificateState || null,
        certificate_expiring_within_days: certificateExpiringWithinDays ? Number(certificateExpiringWithinDays) : null,
        offset: resultsOffset,
        limit: RESULT_PAGE_SIZE,
      };
    const fetchResults = async () => {
      if (!canonicalRefresh) return searchFacilities(searchQuery, auth, useStubAuth, bearerToken);
      // Reconcile the full loaded master window, including infinite-scroll
      // pages. A single page would leave stale rows further down the table.
      const originalCount = previousRequest?.context === searchContext ? previousRequest.items.length : 0;
      const first = await searchFacilities({ ...searchQuery, offset: 0 }, auth, useStubAuth, bearerToken);
      let items = first.items;
      while (!cancelled && searchRequestSequence.current === requestId && refreshOwnerIsCurrent()
        && items.length < originalCount && items.length < first.total_count) {
        const next = await searchFacilities({ ...searchQuery, offset: items.length }, auth, useStubAuth, bearerToken);
        if (!next.items.length) break;
        const combined = appendUniqueResults(items, next.items);
        if (combined.length === items.length) break;
        items = combined;
      }
      return { ...first, items };
    };
    void fetchResults()
      .then((payload) => {
        if (cancelled || searchRequestSequence.current !== requestId) {
          return;
        }
        if (!refreshOwnerIsCurrent()) {
          setSearchResultsRequest({ context: searchContext, requestId, status: "error", error: "Danh sách cơ sở chưa được đồng bộ vì ngữ cảnh hồ sơ đã thay đổi.", items: baseResults, totalCount: baseTotalCount });
          return;
        }
        const nextResults = canonicalRefresh || isFirstPage ? payload.items : appendUniqueResults(baseResults, payload.items);
        if (canonicalRefresh) {
          // Explicit deep-link targets must not shadow fresher canonical rows.
          setResolvedDeepLinkResult(current => {
            if (!current || current.accessGeneration !== accessGeneration) return current;
            const matched = nextResults.find(item => item.result_key === current.result.result_key);
            return matched ? { accessGeneration, result: matched } : current;
          });
        }
        setSearchResultsRequest({
          context: searchContext,
          requestId,
          status: "ready",
          items: nextResults,
          totalCount: payload.total_count,
          quarantinedHistoricalCertificateLegacyIds:
            payload.quarantined_historical_certificate_legacy_ids ?? [],
        });
        const explicitTarget = explicitTargetPending;
        const compatibleRows = explicitTarget && !pendingDeepLink.resultKey
          ? nextResults.filter((item) => matchesCompatibilityHints(item, pendingDeepLink))
          : [];
        const pendingMatch = explicitTarget && pendingDeepLink.resultKey
          ? nextResults.find((item) => item.result_key === pendingDeepLink.resultKey && matchesDeclaredTargetHints(item, pendingDeepLink)) ?? null
          : null;
        const resolveExplicitTarget = (target: FacilitySearchResult) => {
          const resolvedGxpType = target.gxp_type === null ? null : normalizeGxpSelection(target.gxp_type);
          setResolvedDeepLinkResult({ accessGeneration, result: target });
          setSelectedResultKey(target.result_key);
          if (resolvedGxpType !== null) setGxpType(resolvedGxpType);
          setResultResolution("resolved");
          setDeepLinkError(null);

          // A target found through an unfiltered or differently filtered
          // lookup must not leave that lookup universe in the settled table.
          if (pendingTargetGxpConstraint !== resolvedGxpType) {
            setSearchPageRequest({ context: "", offset: 0 });
            setSearchEpoch((current) => current + 1);
          }
        };
        if (pendingMatch) {
          resolveExplicitTarget(pendingMatch);
        } else if (explicitTarget) {
          if (!pendingDeepLink.resultKey && compatibleRows.length > 1) {
            setSelectedResultKey(null);
            setSelectedHistoryId(null);
            setResolvedDeepLinkResult(null);
            setWorkspaceRequest(null);
            resetCertificateWorkspaceState();
            setResultResolution("not_found");
            setDeepLinkError("Không tìm thấy ngữ cảnh được liên kết trong kết quả tra cứu hiện tại.");
          } else if (nextResults.length < payload.total_count) {
            setSearchPageRequest({ context: searchContext, offset: nextResults.length });
          } else if (!pendingDeepLink.resultKey && compatibleRows.length === 1) {
            resolveExplicitTarget(compatibleRows[0]);
          } else {
            setSelectedResultKey(null);
            setSelectedHistoryId(null);
            setResolvedDeepLinkResult(null);
            setWorkspaceRequest(null);
            resetCertificateWorkspaceState();
            setResultResolution("not_found");
            setDeepLinkError("Không tìm thấy ngữ cảnh được liên kết trong kết quả tra cứu hiện tại.");
          }
        } else if (resultResolution === "none" && isFirstPage && payload.items.length > 0 && !selectedResultKey) {
            setSelectedResultKey(payload.items[0].result_key);
        }
      })
      .catch((error: Error) => {
        if (!cancelled && searchRequestSequence.current === requestId) {
          setSearchResultsRequest({
            context: searchContext,
            requestId,
            status: "error",
            error: canonicalRefresh ? `Danh sách cơ sở chưa được đồng bộ. ${error.message}` : error.message,
            items: canonicalRefresh ? baseResults : isFirstPage ? [] : baseResults,
            totalCount: baseTotalCount,
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    auth.role,
    auth.username,
    bearerToken,
    canLoadSecureApi,
    resultsOffset,
    searchContext,
    masterRefreshGeneration,
    useStubAuth,
  ]);

  useEffect(() => {
    if (!selectedResult || !selectedContext) {
      setWorkspaceRequest(null);
      resetCreateInspectionCaseState();
      setSelectedCaseWorkspace(null);
      setCaseWorkspaceError(null);
      setCaseWorkspaceLoading(false);
      setSelectedRemediationCycleId(null);
      setSelectedChangeRequestWorkspace(null);
      setChangeRequestWorkspaceError(null);
      setChangeRequestWorkspaceLoading(false);
      resetCertificateWorkspaceState();
      return;
    }
    let cancelled = false;
    const context = selectedContext;
    const requestId = beginWorkspaceRequest(context);
    if (requestId === null) return;
    resetCreateInspectionCaseState();
    resetCreateChangeRequestState();
    resetCertificateWorkspaceState();
    void getFacilityWorkspace(
      selectedResult.site_id, auth, useStubAuth, selectedResult.gxp_type,
      selectedResult.line_code, bearerToken, selectedResult.production_line_id,
    ).then((payload) => {
      if (!cancelled && committedContextRef.current === context && workspaceRequestSequence.current === requestId) {
        publishWorkspaceRequest({ context, requestId, status: "ready", data: payload });
        setSelectedActionKey((current) => current && payload.action_readiness.some(
          (item) => item.action_key === current && item.readiness_status === "available",
        ) ? current : null);
      }
    }).catch((error: Error) => {
      if (!cancelled) publishWorkspaceRequest({ context, requestId, status: "error", error: error.message });
    });
    return () => { cancelled = true; };
    // Identity, rather than result object allocation, owns request lifecycle.
  }, [auth.role, auth.username, bearerToken, canLoadSecureApi, selectedContext, useStubAuth]);

  useEffect(() => {
    if (!ownedWorkspace) return;
    const workspace = ownedWorkspace;
    if (historyResolution === "pending" && pendingDeepLink.historyId) {
      if (workspace.history.some((row) => row.id === pendingDeepLink.historyId)) {
        setSelectedHistoryId(pendingDeepLink.historyId);
        setHistoryResolution("resolved");
      } else {
        setSelectedHistoryId(null);
        setHistoryResolution("not_found");
        setDeepLinkError("Không tìm thấy hồ sơ được liên kết trong lịch sử ngữ cảnh hiện tại.");
      }
      return;
    }
    if (historyResolution === "none") {
      setSelectedHistoryId((current) => current && workspace.history.some((row) => row.id === current) ? current : workspace.history[0]?.id ?? null);
    }
  }, [historyResolution, pendingDeepLink.historyId, ownedWorkspace]);

  useEffect(() => {
    const requestId = ++caseRequestSequence.current;
    const operationOwner = caseOperationOwner.current;
    setSelectedCaseWorkspace(null);
    setCaseWorkspaceError(null);
    setCaseWorkspaceLoading(false);
    setSelectedRemediationCycleId(null);
    if (!canLoadSecureApi || !selectedHistoryId || selectedHistory?.source_type !== "case") {
      return;
    }
    let cancelled = false;
    setCaseWorkspaceLoading(true);
    void getCaseWorkspace(selectedHistoryId, auth, useStubAuth, bearerToken)
      .then((payload) => {
        if (!cancelled && isCurrentCaseOperation(operationOwner) && caseRequestSequence.current === requestId) {
          assertCaseReadbackOwner(payload, selectedHistoryId);
          setSelectedCaseWorkspace(payload);
          const intent = documentIntent.current;
          const target = intent.pending && documentHint === intent.key && intent.caseId === selectedHistoryId
            && intent.generation === accessGeneration && intent.key
            ? resolveDocumentWorkspace(payload, selectedHistoryId, intent.key) : null;
          if (intent.pending && intent.caseId === selectedHistoryId) {
            intent.pending = false;
            if (target && selectedContext && intent.documentId !== null && intent.documentId === (target.document_id ?? "")
              && intent.parentScope === target.parent_scope && intent.parentId === target.parent_id) {
              const cycleId = target.parent_scope === "capa_cycle" ? target.parent_id : null;
              setVerifiedDocumentIntent({ key: target.checklist_key, documentId: target.document_id, parentScope: target.parent_scope, parentId: target.parent_id, caseId: selectedHistoryId, context: selectedContext, generation: accessGeneration, step: target.workflow_step, cycleId });
              setActiveTab(target.workflow_step);
              setSelectedRemediationCycleId(cycleId ?? resolveSelectedRemediationCycleId(payload, null));
            } else {
              setDocumentHint(null);
              setVerifiedDocumentIntent(null);
              setSelectedRemediationCycleId((current) => resolveSelectedRemediationCycleId(payload, current));
            }
          } else setSelectedRemediationCycleId((current) => resolveSelectedRemediationCycleId(payload, current));
          setCaseWorkspaceError(null);
          setCaseWorkspaceLoading(false);
        }
      })
      .catch((error: Error) => {
        if (!cancelled && isCurrentCaseOperation(operationOwner) && caseRequestSequence.current === requestId) {
          setSelectedCaseWorkspace(null);
          setSelectedRemediationCycleId(null);
          setCaseWorkspaceError({ historyId: selectedHistoryId, message: error.message });
          setCaseWorkspaceLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth, bearerToken, canLoadSecureApi, selectedHistoryId, selectedHistory?.source_type, useStubAuth]);

  useEffect(() => {
    const requestId = ++inspectionPlanReadinessSequence.current;
    const workspace = selectedCaseWorkspace;
    const caseId = workspace?.case_summary.id;
    const item = workspace?.contextual_document_actions.find(candidate =>
      candidate.family_code === "INSPECTION_KE_HOACH_KT"
      && candidate.parent_scope === "case"
      && candidate.parent_id === caseId,
    );
    const action = item?.actions.find(candidate => candidate.action_key === "create" && candidate.available);
    if (!canLoadSecureApi || !workspace || !caseId || !item || !action) {
      setInspectionPlanReadiness(null);
      return;
    }
    const expectedEndpoint = `/cases/${caseId}/documents/inspection-ke-hoach-kt/render`;
    if (
      action.family_code !== item.family_code
      || action.parent_scope !== "case"
      || action.parent_id !== caseId
      || action.create_http_method !== "POST"
      || action.create_input_readiness !== "CANONICAL_INPUT_READY"
      || action.create_endpoint !== expectedEndpoint
    ) {
      setInspectionPlanReadiness({
        case_id: caseId,
        family_code: "INSPECTION_KE_HOACH_KT",
        status: "error",
        message: "Backend chưa trả create contract KHKT đầy đủ hoặc ngữ cảnh đã thay đổi.",
      });
      return;
    }

    const controller = new AbortController();
    setInspectionPlanReadiness({ case_id: caseId, family_code: "INSPECTION_KE_HOACH_KT", status: "loading" });
    void getCaseInspectionPlanRuntimeReadiness(caseId, auth, useStubAuth, bearerToken, controller.signal)
      .then(readiness => {
        if (controller.signal.aborted || inspectionPlanReadinessSequence.current !== requestId) return;
        if (
          readiness.case_id !== caseId
          || readiness.family_code !== "INSPECTION_KE_HOACH_KT"
          || readiness.gxp_type !== workspace.case_summary.gxp_type
          || (readiness.ready_to_attempt_render && (
            readiness.canonical_input_status !== "ready"
            || readiness.template_binary_status !== "ready"
            || readiness.inspection_folder_status !== "ready"
          ))
        ) {
          setInspectionPlanReadiness({
            case_id: caseId,
            family_code: "INSPECTION_KE_HOACH_KT",
            status: "error",
            message: "Readiness KHKT không khớp hồ sơ hoặc contract hiện tại.",
          });
          return;
        }
        setInspectionPlanReadiness({
          case_id: caseId,
          family_code: "INSPECTION_KE_HOACH_KT",
          status: readiness.ready_to_attempt_render ? "ready" : "blocked",
          readiness,
        });
      })
      .catch(error => {
        if (controller.signal.aborted || inspectionPlanReadinessSequence.current !== requestId) return;
        setInspectionPlanReadiness({
          case_id: caseId,
          family_code: "INSPECTION_KE_HOACH_KT",
          status: "error",
          message: inspectionPlanReadinessError(error),
        });
      });
    return () => controller.abort();
  }, [
    auth,
    bearerToken,
    canLoadSecureApi,
    inspectionPlanReadinessRetry,
    selectedCaseWorkspace,
    useStubAuth,
  ]);

  useEffect(() => {
    const requestId = ++changeRequestSequence.current;
    const operationOwner = caseOperationOwner.current;
    setSelectedChangeRequestWorkspace(null);
    setChangeRequestWorkspaceError(null);
    setChangeRequestWorkspaceLoading(false);
    if (!canLoadSecureApi || !selectedHistoryId || selectedHistory?.source_type !== "change_request") {
      return;
    }
    let cancelled = false;
    setChangeRequestWorkspaceLoading(true);
    void getChangeRequestWorkspace(selectedHistoryId, auth, useStubAuth, bearerToken)
      .then((payload) => {
        if (!cancelled && isCurrentCaseOperation(operationOwner) && changeRequestSequence.current === requestId) {
          setSelectedChangeRequestWorkspace(payload);
          setChangeRequestWorkspaceError(null);
          setChangeRequestWorkspaceLoading(false);
        }
      })
      .catch((error: Error) => {
        if (!cancelled && isCurrentCaseOperation(operationOwner) && changeRequestSequence.current === requestId) {
          setSelectedChangeRequestWorkspace(null);
          setChangeRequestWorkspaceError({ historyId: selectedHistoryId, message: error.message });
          setChangeRequestWorkspaceLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth, bearerToken, canLoadSecureApi, selectedHistoryId, selectedHistory?.source_type, useStubAuth]);

  useEffect(() => {
    if (!selectedResult || !gxpListOwner) {
      return;
    }
    const owner = gxpListOwner;
    const requestId = ++gxpListRequestSequence.current;
    const retainsCurrentOwner = gxpCertificatesOwner === owner;
    let cancelled = false;
    setGxpCertificatesOwner(owner);
    if (!retainsCurrentOwner) setGxpCertificates([]);
    setGxpCertificatesError(null);
    setGxpCertificatesLoading(true);
    void listSiteGxpCertificates(
      selectedResult.site_id,
      auth,
      useStubAuth,
      selectedResult.gxp_type,
      selectedResult.line_code,
      bearerToken,
      selectedResult.production_line_id,
    )
      .then((payload) => {
        if (cancelled || gxpListRequestSequence.current !== requestId) {
          return;
        }
        if (payload.items.some(item => item.site_id !== selectedResult.site_id
          || (selectedResult.gxp_type && item.certificate_type !== selectedResult.gxp_type))) {
          throw new Error("Danh sách giấy chứng nhận không khớp cơ sở hoặc loại GxP.");
        }
        setGxpCertificates(payload.items);
        setGxpCertificatesError(null);
        setGxpCertificatesLoading(false);
        const current = certificateSelectionRef.current;
        const next = requestedGxpCertificateId !== null
          ? payload.items.find((item) => item.certificate_id === requestedGxpCertificateId)?.certificate_id ?? null
          : current.gxpOwner === owner && current.gxp
          && payload.items.some((item) => item.certificate_id === current.gxp)
          ? current.gxp : payload.items[0]?.certificate_id ?? null;
        if (requestedGxpCertificateId !== null && !next) setDeepLinkError("Không tìm thấy giấy chứng nhận trong ngữ cảnh đã chọn.");
        setSelectedGxpCertificateOwner(owner);
        setSelectedGxpCertificateId(next);
      })
      .catch((error: Error) => {
        if (!cancelled && gxpListRequestSequence.current === requestId) {
          setGxpCertificatesError(error.message);
          setGxpCertificatesLoading(false);
          if (!retainsCurrentOwner) {
            setSelectedGxpCertificateOwner(owner);
            setSelectedGxpCertificateId(null);
          }
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth.role, auth.username, bearerToken, gxpListOwner, selectedResult, useStubAuth, requestedGxpCertificateId]);

  useEffect(() => {
    if (!selectedGxpCertificateId || !expectedGxpDetailOwner) {
      return;
    }
    const owner = expectedGxpDetailOwner;
    const requestId = ++gxpDetailRequestSequence.current;
    let cancelled = false;
    setGxpCertificateDetailOwner(owner);
    setGxpCertificateDetail(null);
    setGxpCertificateDetailFailure(null);
    setGxpCertificateDetailLoading(true);
    void getGxpCertificateDetail(selectedGxpCertificateId, auth, useStubAuth, bearerToken)
      .then((payload) => {
        if (!cancelled && gxpDetailRequestSequence.current === requestId) {
          const listed = gxpCertificatesRef.current.find(item => item.certificate_id === selectedGxpCertificateId);
          if (payload.certificate_id !== selectedGxpCertificateId || payload.site_id !== selectedCertificateSiteId
            || (selectedCertificateGxpType && payload.certificate_type !== selectedCertificateGxpType)
            || !listed || payload.certificate_type !== listed.certificate_type || payload.case_id !== listed.case_id) {
            throw new Error("Chi tiết giấy chứng nhận không khớp định danh hoặc ngữ cảnh.");
          }
          setGxpCertificateDetail(payload);
          setGxpCertificateDetailFailure(null);
          setGxpCertificateDetailLoading(false);
        }
      })
      .catch((error: Error) => {
        if (!cancelled && gxpDetailRequestSequence.current === requestId) {
          setGxpCertificateDetail(null);
          setGxpCertificateDetailFailure({ owner, message: error.message });
          setGxpCertificateDetailLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth.role, auth.username, bearerToken, expectedGxpDetailOwner, selectedGxpCertificateId, useStubAuth, selectedCertificateSiteId, selectedCertificateGxpType]);

  useEffect(() => {
    if (!selectedResult || !eligibilityListOwner) {
      return;
    }
    const owner = eligibilityListOwner;
    const requestId = ++eligibilityListRequestSequence.current;
    const retainsCurrentOwner = eligibilityCertificatesOwner === owner;
    let cancelled = false;
    setEligibilityCertificatesOwner(owner);
    if (!retainsCurrentOwner) {
      setEligibilityCertificates([]);
      setEligibilityIssueReadiness(null);
    }
    setEligibilityCertificatesError(null);
    setEligibilityCertificatesLoading(true);
    void listSiteBusinessEligibilityCertificates(
      selectedResult.site_id,
      auth,
      useStubAuth,
      bearerToken,
    )
      .then((payload) => {
        if (cancelled || eligibilityListRequestSequence.current !== requestId) {
          return;
        }
        setEligibilityCertificates(payload.items);
        setEligibilityIssueReadiness(payload.issue_readiness);
        setEligibilityCertificatesError(null);
        setEligibilityCertificatesLoading(false);
        const current = certificateSelectionRef.current;
        const next = current.eligibilityOwner === owner && current.eligibility
          && payload.items.some((item) => item.business_eligibility_certificate_id === current.eligibility)
          ? current.eligibility : payload.items[0]?.business_eligibility_certificate_id ?? null;
        setSelectedEligibilityCertificateOwner(owner);
        setSelectedEligibilityCertificateId(next);
      })
      .catch((error: Error) => {
        if (!cancelled && eligibilityListRequestSequence.current === requestId) {
          setEligibilityIssueReadiness(null);
          setEligibilityCertificatesError(error.message);
          setEligibilityCertificatesLoading(false);
          if (!retainsCurrentOwner) {
            setSelectedEligibilityCertificateOwner(owner);
            setSelectedEligibilityCertificateId(null);
          }
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth.role, auth.username, bearerToken, eligibilityListOwner, selectedResult, useStubAuth]);

  useEffect(() => {
    if (!selectedEligibilityCertificateId || !expectedEligibilityDetailOwner) {
      return;
    }
    const owner = expectedEligibilityDetailOwner;
    const requestId = ++eligibilityDetailRequestSequence.current;
    let cancelled = false;
    setEligibilityCertificateDetailOwner(owner);
    setEligibilityCertificateDetail(null);
    setEligibilityCertificateDetailFailure(null);
    setEligibilityCertificateDetailLoading(true);
    void getBusinessEligibilityDetail(selectedEligibilityCertificateId, auth, useStubAuth, bearerToken)
      .then((payload) => {
        if (!cancelled && eligibilityDetailRequestSequence.current === requestId) {
          setEligibilityCertificateDetail(payload);
          setEligibilityCertificateDetailFailure(null);
          setEligibilityCertificateDetailLoading(false);
        }
      })
      .catch((error: Error) => {
        if (!cancelled && eligibilityDetailRequestSequence.current === requestId) {
          setEligibilityCertificateDetail(null);
          setEligibilityCertificateDetailFailure({ owner, message: error.message });
          setEligibilityCertificateDetailLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth.role, auth.username, bearerToken, expectedEligibilityDetailOwner, selectedEligibilityCertificateId, useStubAuth]);

  useEffect(() => {
    if (!selectedResult || !expectedEligibilityBasisOwner) {
      setEligibilityBasisCertificates([]);
      setEligibilityBasisOwner(null);
      setEligibilityBasisLoading(false);
      setEligibilityBasisError(null);
      return;
    }
    const owner = expectedEligibilityBasisOwner;
    const requestId = ++eligibilityBasisRequestSequence.current;
    let cancelled = false;
    setEligibilityBasisOwner(owner);
    setEligibilityBasisCertificates([]);
    setEligibilityBasisError(null);
    setEligibilityBasisLoading(true);
    void listSiteGxpCertificates(selectedResult.site_id, auth, useStubAuth, null, null, bearerToken, null)
      .then((payload) => {
        if (!cancelled && eligibilityBasisRequestSequence.current === requestId) {
          setEligibilityBasisCertificates(payload.items);
          setEligibilityBasisLoading(false);
          setEligibilityBasisError(null);
        }
      })
      .catch((error: Error) => {
        if (!cancelled && eligibilityBasisRequestSequence.current === requestId) {
          setEligibilityBasisCertificates([]);
          setEligibilityBasisLoading(false);
          setEligibilityBasisError(error.message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [auth.role, auth.username, bearerToken, expectedEligibilityBasisOwner, selectedResult, useStubAuth]);

  useLayoutEffect(() => {
    if (reassessmentIntent && (reassessmentIntent.context !== selectedContext || reassessmentIntent.historyId !== (selectedHistory?.id ?? null))) {
      resetCreateInspectionCaseState();
    }
  }, [reassessmentIntent, selectedContext, selectedHistory?.id]);

  useEffect(() => {
    if (!reassessmentDialogOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !createInspectionCasePending && reassessmentPhase === "idle") {
        event.preventDefault();
        closeReassessmentDialog();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [createInspectionCasePending, reassessmentDialogOpen, reassessmentPhase]);

  function resetDependentContext() {
    setSearchPageRequest({ context: "", offset: 0 });
    setSelectedResultKey(null);
    setSelectedHistoryId(null);
    setResolvedDeepLinkResult(null);
    setPendingDeepLink({ resultKey: null, requestedGxpType: null, historyId: null, siteId: null, contextGxp: null, productionLineId: null, lineCode: null });
    setResultResolution("none");
    setHistoryResolution("none");
    setDeepLinkError(null);
    setSelectedFacilityTab(DEFAULT_FACILITY_TAB);
    setActiveTab(DEFAULT_EVENT_TAB);
    setWorkspaceRequest(null);
    resetCreateInspectionCaseState();
    resetCreateChangeRequestState();
    setSelectedCaseWorkspace(null);
    setCaseWorkspaceError(null);
    setCaseWorkspaceLoading(false);
    setSelectedRemediationCycleId(null);
    setSelectedChangeRequestWorkspace(null);
    setChangeRequestWorkspaceError(null);
    setChangeRequestWorkspaceLoading(false);
    resetCertificateWorkspaceState();
  }

  function updateFilter(field: "facilityName" | "certificateScope" | "caseState" | "gxpType" | "generalQuery" | "province" | "certificateState" | "certificateExpiringWithinDays", value: string) {
    startTransition(() => {
      resetDependentContext();
      if (field === "facilityName") {
        setFacilityName(value);
      } else if (field === "certificateScope") {
        setCertificateScope(value);
      } else if (field === "gxpType") {
        setGxpType(value);
      } else if (field === "caseState") {
        setCaseStates(value ? [value] : []);
      } else if (field === "generalQuery") {
        setGeneralQuery(value);
      } else if (field === "province") {
        setProvince(value);
      } else if (field === "certificateState") {
        setCertificateState(value);
      } else if (field === "certificateExpiringWithinDays") {
        setCertificateExpiringWithinDays(value);
      }
    });
  }

  function loadMoreResults() {
    if (resultsLoading || !hasMoreResults) {
      return;
    }
    setSearchPageRequest({ context: searchContext, offset: results.length });
  }

  function selectResultFromTable(resultKey: string) {
    setRequestedGxpCertificateId(null);
    // Re-activating the settled canonical row is not a context change. Keep
    // its selected history and editors; unresolved deep links remain escapable.
    if (selectedResult?.result_key === resultKey && !deepLinkError
      && (resultResolution === "none" || resultResolution === "resolved")
      && (historyResolution === "none" || historyResolution === "resolved")) return;
    if (returnQueue) setActiveTab(DEFAULT_EVENT_TAB);
    documentIntent.current.pending = false;
    setDocumentHint(null);
    setVerifiedDocumentIntent(null);
    setPendingDeepLink({ resultKey: null, requestedGxpType: null, historyId: null, siteId: null, contextGxp: null, productionLineId: null, lineCode: null });
    setResultResolution("none");
    setResolvedDeepLinkResult(null);
    setHistoryResolution("none");
    setDeepLinkError(null);
    setSelectedResultKey(resultKey);
    setSelectedHistoryId(null);
  }

  async function refreshSelectedFacilityWorkspace(preferredHistoryId: string | null, operationOwner?: typeof caseOperationOwner.current) {
    if (!selectedResult || !selectedContext) return null;
    if (operationOwner && !isCurrentCaseOperation(operationOwner)) return null;
    const context = selectedContext;
    const requestId = beginWorkspaceRequest(context);
    // A mutation may finish after navigation. Its confirmed backend result is
    // retained, but its follow-up must not replace the new context's request.
    if (requestId === null) return null;
    try {
      const payload = await getFacilityWorkspace(
        selectedResult.site_id, auth, useStubAuth, selectedResult.gxp_type,
        selectedResult.line_code, bearerToken, selectedResult.production_line_id,
      );
      if (committedContextRef.current !== context || workspaceRequestSequence.current !== requestId) return null;
      publishWorkspaceRequest({ context, requestId, status: "ready", data: payload });
      if (!operationOwner || isCurrentCaseOperation(operationOwner)) setSelectedHistoryId((current) => {
        const preferred = preferredHistoryId ?? current;
        return preferred && payload.history.some((row) => row.id === preferred) ? preferred : payload.history[0]?.id ?? null;
      });
      return payload;
    } catch (error) {
      publishWorkspaceRequest({ context, requestId, status: "error", error: error instanceof Error ? error.message : "Không tải được workspace." });
      throw error;
    }
  }

  async function refreshWorkspaceAfterCreate(createdCaseId: string, operationOwner: typeof caseOperationOwner.current) {
    if (!isCurrentCaseOperation(operationOwner)) return null;
    if (committedContextRef.current === selectedContext) resetCertificateWorkspaceState();
    const payload = await refreshSelectedFacilityWorkspace(createdCaseId, operationOwner);
    // A returned list is not evidence of creation unless it contains the exact new Case.
    if (!payload?.history.some(row => row.id === createdCaseId && row.source_type === "case")) return null;
    setSelectedFacilityTab(DEFAULT_FACILITY_TAB);
    setActiveTab(DEFAULT_EVENT_TAB);
    return payload;
  }

  async function refreshSelectedChangeRequestWorkspace(changeRequestId: string, operationOwner: typeof caseOperationOwner.current) {
    if (!isCurrentCaseOperation(operationOwner)) return null;
    const requestId = ++changeRequestSequence.current;
    const payload = await getChangeRequestWorkspace(changeRequestId, auth, useStubAuth, bearerToken);
    if (!isCurrentCaseOperation(operationOwner) || changeRequestSequence.current !== requestId) return null;
    if (payload.id !== changeRequestId) throw new Error("Workspace không khớp yêu cầu thay đổi đã chọn.");
    setSelectedChangeRequestWorkspace(payload);
    setChangeRequestWorkspaceError(null);
    return payload;
  }

  async function runSelectedChangeRequestMutation(
    mutation: (changeRequestId: string) => Promise<unknown>,
  ) {
    if (!selectedHistory || selectedHistory.source_type !== "change_request") {
      throw new Error("Chưa chọn yêu cầu thay đổi để cập nhật.");
    }
    const changeRequestId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      async () => {
        try {
          await mutation(changeRequestId);
        } catch (error) {
          const status = (error as Error & { status?: number }).status;
          if (status === 409) {
            await Promise.all([
              refreshSelectedChangeRequestWorkspace(changeRequestId, operationOwner).catch(() => undefined),
              refreshSelectedFacilityWorkspace(changeRequestId, operationOwner).catch(() => undefined),
            ]);
          }
          throw error;
        }
      },
      async () => {
        const [readback] = await Promise.all([
          refreshSelectedChangeRequestWorkspace(changeRequestId, operationOwner),
          refreshSelectedFacilityWorkspace(changeRequestId, operationOwner).catch(() => undefined),
        ]);
        return readback;
      },
    );
  }

  async function handleChangeRequestIssuedBusinessEligibilityLoad(
    businessEligibilityCertificateId: string,
  ) {
    if (!selectedResult) {
      throw new Error("Chưa chọn cơ sở để tải GCN đủ điều kiện.");
    }
    const [detail, basisPayload] = await Promise.all([
      getBusinessEligibilityDetail(
        businessEligibilityCertificateId,
        auth,
        useStubAuth,
        bearerToken,
      ),
      listSiteGxpCertificates(
        selectedResult.site_id,
        auth,
        useStubAuth,
        null,
        null,
        bearerToken,
        null,
      ),
    ]);
    return {
      detail,
      basisCertificates: basisPayload.items,
    };
  }

  async function handleChangeRequestIssuedBusinessEligibilityEdit(
    businessEligibilityCertificateId: string,
    payload: BusinessEligibilityLatestVersionUpsertRequest,
  ) {
    await runSelectedChangeRequestMutation(() =>
      upsertBusinessEligibilityLatestVersion(
        businessEligibilityCertificateId,
        payload,
        auth,
        useStubAuth,
        bearerToken,
      ));
  }

  async function handleChangeRequestIssuedCertificateLoad(
    certificateId: string,
  ) {
    return getGxpCertificateDetail(
      certificateId,
      auth,
      useStubAuth,
      bearerToken,
    );
  }

  async function handleChangeRequestIssuedCertificateEdit(
    certificateId: string,
    payload: CertificateLatestVersionUpsertRequest,
  ) {
    await runSelectedChangeRequestMutation(() =>
      upsertGxpCertificateLatestVersion(
        certificateId,
        payload,
        auth,
        useStubAuth,
        bearerToken,
      ));
  }

  async function handleChangeRequestIssuedBusinessEligibilityPromote(
    businessEligibilityCertificateId: string,
    expectedVersion: number,
  ) {
    await runSelectedChangeRequestMutation(() =>
      promoteBusinessEligibilityCurrent(
        businessEligibilityCertificateId,
        expectedVersion,
        auth,
        useStubAuth,
        bearerToken,
      ));
  }

  async function handleChangeRequestIssuedCertificatePromote(
    certificateId: string,
    expectedVersion: number,
  ) {
    await runSelectedChangeRequestMutation(() =>
      promoteGxpCertificateCurrent(
        certificateId,
        expectedVersion,
        auth,
        useStubAuth,
        bearerToken,
      ));
  }

  async function handleChangeRequestBusinessEligibilitySuccessorIssue(
    payload: ChangeRequestBusinessEligibilitySuccessorIssueRequest,
  ) {
    await runSelectedChangeRequestMutation((changeRequestId) =>
      issueChangeRequestBusinessEligibilitySuccessor(
        changeRequestId,
        payload,
        auth,
        useStubAuth,
        bearerToken,
      ));
  }

  async function handleChangeRequestCertificateSuccessorIssue(
    payload: ChangeRequestCertificateSuccessorIssueRequest,
  ) {
    await runSelectedChangeRequestMutation((changeRequestId) =>
      issueChangeRequestCertificateSuccessor(
        changeRequestId,
        payload,
        auth,
        useStubAuth,
        bearerToken,
      ));
  }

  async function handleChangeRequestHeaderUpdate(payload: ChangeRequestUpdateRequest) {
    await runSelectedChangeRequestMutation((changeRequestId) =>
      updateChangeRequest(changeRequestId, payload, auth, useStubAuth, bearerToken));
  }

  async function handleChangeRequestDetailCreate(payload: ChangeRequestDetailCreateRequest) {
    await runSelectedChangeRequestMutation((changeRequestId) =>
      createChangeRequestDetail(changeRequestId, payload, auth, useStubAuth, bearerToken));
  }

  async function handleChangeRequestDetailUpdate(changeDetailId: string, payload: ChangeRequestDetailUpdateRequest) {
    await runSelectedChangeRequestMutation(() =>
      updateChangeRequestDetail(changeDetailId, payload, auth, useStubAuth, bearerToken));
  }

  async function handleChangeApprovalUpsert(payload: ChangeApprovalUpsertRequest) {
    await runSelectedChangeRequestMutation((changeRequestId) =>
      upsertChangeApproval(changeRequestId, payload, auth, useStubAuth, bearerToken));
  }

  async function handleChangeRequestTransition(payload: ChangeRequestTransitionRequest) {
    await runSelectedChangeRequestMutation((changeRequestId) =>
      transitionChangeRequest(changeRequestId, payload, auth, useStubAuth, bearerToken));
  }

  async function handleCaseApplicationSave(payload: CaseApplicationUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => upsertCaseApplication(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
    if (isCurrentCaseOperation(operationOwner)) await refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined);
  }

  async function handleResolveInspectionFolder() {
    const summary = selectedCaseWorkspace?.case_summary;
    if (!summary || summary.legacy_site_id === null || !summary.legacy_inspection_code) {
      throw new Error("Hồ sơ chưa có đủ định danh legacy để tra cứu thư mục kiểm tra.");
    }
    return getInspectionFolder(
      {
        caseId: summary.id,
        siteLegacyId: summary.legacy_site_id,
        inspectionLegacyCode: summary.legacy_inspection_code,
      },
      auth,
      useStubAuth,
      bearerToken,
    );
  }

  async function handleInspectionPlanSave(payload: InspectionPlanUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => upsertInspectionPlan(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
  }

  async function handleInspectionOutcomeSave(payload: InspectionOutcomeUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => upsertInspectionOutcome(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
    await refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined);
  }

  async function handleInspectionPeriodSegmentsSave(payload: import("../types").InspectionPeriodSegmentsUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") throw new Error("Chưa chọn hồ sơ để cập nhật các đợt kiểm tra.");
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => upsertInspectionPeriodSegments(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
    await refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined);
  }

  async function runSelectedApprovalMutation<T>(caseId: string, operationOwner: typeof caseOperationOwner.current, submitted: ApprovalSubmittedCommand, write: () => Promise<T>): Promise<T> {
    const key = JSON.stringify([accessGeneration, useStubAuth, caseId]);
    if (approvalWrites.current.has(key)) throw new ApprovalMutationRecoveryError("Thao tác trình đang chờ xử lý hoặc cần tải lại hồ sơ để xác minh.");
    // Capture exactly what is sent before the write. Retain it while pending
    // or unknown; do not infer a committed PCT/CT from this in-memory record.
    if (submitted.caseId !== caseId) throw new Error("Chủ sở hữu lệnh trình phê duyệt không nhất quán.");
    approvalWrites.current.set(key, submitted);
    setApprovalPhases(current => ({ ...current, [key]: "pending" }));
    try {
      const response = await runApprovalMutation(write, () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner));
      approvalWrites.current.delete(key);
      setApprovalPhases(current => { const next = { ...current }; delete next[key]; return next; });
      return response;
    } catch (error) {
      if (error instanceof ApprovalMutationRecoveryError) setApprovalPhases(current => ({ ...current, [key]: "review" }));
      else {
        approvalWrites.current.delete(key);
        setApprovalPhases(current => { const next = { ...current }; delete next[key]; return next; });
      }
      throw error;
    }
  }

  async function handleCreateApprovalSubmission(stage: "PCT" | "CT", payload: import("../types").InspectionApprovalSubmissionCreateRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") throw new Error("Chưa chọn hồ sơ để tạo trình phê duyệt.");
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    return runSelectedApprovalMutation(caseId, operationOwner, {
      kind: "create", caseId, stage, request: { ...payload },
    }, () => createInspectionApprovalSubmission(caseId, stage, payload, auth, useStubAuth, bearerToken));
  }

  async function handleCompleteApprovalSubmission(submissionId: string, payload: import("../types").InspectionApprovalSubmissionCompleteRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") throw new Error("Chưa chọn hồ sơ để hoàn tất trình phê duyệt.");
    const operationOwner = caseOperationOwner.current;
    const caseId = selectedHistory.id;
    return runSelectedApprovalMutation(caseId, operationOwner, {
      kind: "complete", caseId, submissionId, request: { ...payload },
    }, () => completeInspectionApprovalSubmission(submissionId, payload, auth, useStubAuth, bearerToken));
  }

  async function handleBindApprovalDocument(submissionId: string, payload: import("../types").ApprovalDocumentBindRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") throw new Error("Chưa chọn hồ sơ để liên kết tài liệu PCT/CT.");
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    // A binding POST may commit even if its HTTP response is lost. The caller
    // uses the scoped readback GET to prove the result; never replay POST here.
    const result = await bindApprovalSubmissionDocument(submissionId, payload, auth, useStubAuth, bearerToken);
    if (caseOperationOwner.current !== operationOwner || selectedHistory?.id !== caseId) {
      throw new Error("Case owner changed before approval document binding response.");
    }
    return result;
  }

  async function handleReadApprovalDocuments(submissionId: string) {
    if (!selectedHistory || selectedHistory.source_type !== "case") throw new Error("Chưa chọn hồ sơ để đọc liên kết tài liệu.");
    return readApprovalSubmissionDocuments(submissionId, auth, useStubAuth, bearerToken);
  }

  async function handleApprovalDocumentsConfirmed(caseId: string) {
    const operationOwner = caseOperationOwner.current;
    // An old async callback may retain selectedHistory from Case A after the
    // active owner moved to B. The live operation-owner ref is authoritative.
    if (!selectedHistory || selectedHistory.source_type !== "case"
        || selectedHistory.id !== caseId || operationOwner.historyId !== caseId) return;
    await refreshSelectedCaseWorkspace(caseId, undefined, operationOwner);
  }

  async function handleOpenApprovalDocument(submissionId: string, documentId: string) {
    if (!selectedHistory || selectedHistory.source_type !== "case" || !selectedCaseWorkspace) {
      throw new Error("Chưa chọn hồ sơ để mở tài liệu lần trình.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    const submission = selectedCaseWorkspace.inspection.approval_submissions.find(value =>
      value.approval_submission_id === submissionId && value.case_id === caseId);
    const link = selectedCaseWorkspace.inspection.approval_document_links?.find(value =>
      value.approval_submission_id === submissionId && value.document_id === documentId
      && value.stage === submission?.stage && value.round_no === submission?.round_no);
    if (!submission || !link) throw new Error("Tài liệu không có liên kết canonical với lần trình đang chọn.");
    const intent = {};
    approvalDocumentOpenIntent.current = intent;
    try {
      const response = await openApprovalSubmissionDocumentCurrentContent(
        submissionId, documentId, auth, useStubAuth, bearerToken,
      );
      if (approvalDocumentOpenIntent.current !== intent || !isCurrentCaseOperation(operationOwner)) return;
      const objectUrl = URL.createObjectURL(response.blob);
      window.open(objectUrl, "_blank", "noopener");
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
    } catch (error) {
      // A later round/document or Case has superseded this read. Its failure
      // belongs to the stale owner too, so it must not replace the live UI.
      if (approvalDocumentOpenIntent.current !== intent || !isCurrentCaseOperation(operationOwner)) return;
      throw error;
    } finally {
      if (approvalDocumentOpenIntent.current === intent) approvalDocumentOpenIntent.current = null;
    }
  }

  async function handleCaseTransition(payload: import("../types").CaseTransitionRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") throw new Error("Chưa chọn hồ sơ để chuyển trạng thái.");
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      async () => {
        try { await transitionCase(caseId, payload, auth, useStubAuth, bearerToken); }
        catch (error) {
          const status = (error as Error & { status?: number }).status;
          if (status === 409) await Promise.all([
            refreshSelectedCaseWorkspace(caseId, undefined, operationOwner).catch(() => undefined),
            refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined),
          ]);
          throw error;
        }
      },
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
    await refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined);
    // Only the verified post-transition owner may invalidate the master view.
    // Search is re-fetched from the authoritative API; never optimistically
    // patch the row to the requested target state or replay the transition.
    if (isCurrentCaseOperation(operationOwner)) setMasterRefreshGeneration(current => current + 1);
  }

  async function handleFinalizeInspectionOutcome(payload: InspectionFinalEvaluationRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để hoàn tất đánh giá.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => finalizeInspectionOutcome(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
    await refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined);
  }

  async function handleInspectionTeamSave(payload: InspectionTeamUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật đoàn kiểm tra.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      async () => {
        try { await upsertInspectionTeam(caseId, payload, auth, useStubAuth, bearerToken); }
        catch (error) {
          const status = (error as Error & { status?: number }).status;
          if (status === 409) await refreshSelectedCaseWorkspace(caseId, undefined, operationOwner).catch(() => undefined);
          throw error;
        }
      },
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
  }

  function handleLoadInspectionTeamIdentityOptions(): Promise<InspectionTeamIdentityOption[]> {
    return listInspectionTeamIdentityOptions(auth, useStubAuth, bearerToken);
  }

  async function handleEvaluationScopeSave(payload: EvaluationScopeUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => upsertEvaluationScope(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
  }

  async function handleCaseAssessmentSave(payload: CaseAssessmentUpsertRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => upsertCaseAssessment(caseId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, undefined, operationOwner),
    );
  }

  // Every command must carry its original committed owner across the await.
  async function refreshSelectedCaseWorkspace(caseId: string, preferredCycleId: string | null | undefined, operationOwner: typeof caseOperationOwner.current) {
    if (!isCurrentCaseOperation(operationOwner) || documentContextRef.current.historyId !== caseId) return null;
    const requestId = ++caseRequestSequence.current;
    let payload: CaseWorkspace;
    try {
      payload = await getCaseWorkspace(caseId, auth, useStubAuth, bearerToken);
    } catch (value) {
      if (!isCurrentCaseOperation(operationOwner) || caseRequestSequence.current !== requestId) return null;
      throw new Error(`Đã nhận phản hồi lưu nhưng không tải lại được workspace hồ sơ. ${value instanceof Error ? value.message : ""}`);
    }
    if (!isCurrentCaseOperation(operationOwner) || documentContextRef.current.historyId !== caseId || caseRequestSequence.current !== requestId) return null;
    assertCaseReadbackOwner(payload, caseId);
    setSelectedCaseWorkspace(payload);
    setCaseWorkspaceError(null);
    setSelectedRemediationCycleId((current) => resolveSelectedRemediationCycleId(payload, preferredCycleId ?? current));
    return payload;
  }

  async function handleCreateCapaCycle(payload: CapaCycleCreateRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    let cycleId: string | undefined;
    await runCaseFieldMutation(
      async () => { cycleId = (await createCapaCycle(caseId, payload, auth, useStubAuth, bearerToken)).capa_cycle_id; },
      () => refreshSelectedCaseWorkspace(caseId, cycleId, operationOwner),
    );
  }

  async function handleUpdateCapaCycle(cycleId: string, payload: CapaCycleUpdateRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => updateCapaCycle(cycleId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, cycleId, operationOwner),
    );
  }

  async function handleSubmitCapaCycle(cycleId: string, payload: CapaCycleSubmitRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => submitCapaCycle(cycleId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, cycleId, operationOwner),
    );
  }

  async function handleAssessCapaCycle(cycleId: string, payload: CapaCycleAssessRequest) {
    if (!selectedHistory || selectedHistory.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ để cập nhật.");
    }
    const caseId = selectedHistory.id;
    const operationOwner = caseOperationOwner.current;
    await runCaseFieldMutation(
      () => assessCapaCycle(cycleId, payload, auth, useStubAuth, bearerToken),
      () => refreshSelectedCaseWorkspace(caseId, cycleId, operationOwner),
    );
  }

  async function refreshBusinessEligibilityAfterMutation(certificateId: string, selectIssued: boolean, selectionGeneration: number, isOwnerCurrent: () => boolean = () => true, requireCurrent = false) {
    if (!selectedResult || !isCurrentContext() || !eligibilityListOwner || !isOwnerCurrent()) return null;
    const listOwner = eligibilityListOwner;
    const detailOwner = JSON.stringify(["eligibility-detail", listOwner, certificateId]);
    const [detailPayload, listPayload] = await Promise.all([
      getBusinessEligibilityDetail(certificateId, auth, useStubAuth, bearerToken),
      listSiteBusinessEligibilityCertificates(selectedResult.site_id, auth, useStubAuth, bearerToken),
    ]);
    if (!isOwnerCurrent() || !isCurrentContext() || certificateOwnerRef.current.eligibilityList !== listOwner || certificateSelectionRef.current.eligibilityGeneration !== selectionGeneration) return null;
    if (!selectIssued && (certificateSelectionRef.current.eligibilityOwner !== listOwner || certificateSelectionRef.current.eligibility !== certificateId)) return null;
    assertEligibilityCertificateMutationReadback(certificateId, selectedResult.site_id, detailPayload, listPayload.items, requireCurrent);
    setSelectedEligibilityCertificateOwner(listOwner);
    setSelectedEligibilityCertificateId(certificateId);
    setEligibilityCertificateDetailOwner(detailOwner);
    setEligibilityCertificateDetail(detailPayload);
    setEligibilityCertificateDetailFailure(null);
    setEligibilityCertificatesOwner(listOwner);
    setEligibilityCertificates(listPayload.items);
    setEligibilityIssueReadiness(listPayload.issue_readiness);
    return detailPayload;
  }

  async function handleIssueBusinessEligibility(payload: BusinessEligibilityIssueRequest) {
    if (!selectedResult) {
      throw new Error("Chưa chọn cơ sở để cấp GCN đủ điều kiện.");
    }
    const generation = certificateSelectionRef.current.eligibilityGeneration;
    const owner = eligibilityIssueOwner.current;
    let certificateId = "";
    await runCaseFieldMutation(
      async () => { certificateId = (await issueBusinessEligibility(selectedResult.site_id, payload, auth, useStubAuth, bearerToken)).business_eligibility_certificate_id; },
      () => refreshBusinessEligibilityAfterMutation(certificateId, true, generation, () => eligibilityIssueOwner.current === owner),
    );
  }

  async function handleBusinessEligibilityLatestVersionUpdate(payload: BusinessEligibilityLatestVersionUpsertRequest) {
    if (!selectedEligibilityCertificateId) {
      throw new Error("Chưa chọn GCN đủ điều kiện để cập nhật.");
    }
    const generation = certificateSelectionRef.current.eligibilityGeneration;
    let mutationAccepted = false;
    try {
      await upsertBusinessEligibilityLatestVersion(
        selectedEligibilityCertificateId,
        payload,
        auth,
        useStubAuth,
        bearerToken,
      );
      mutationAccepted = true;
      const canonical = await refreshBusinessEligibilityAfterMutation(selectedEligibilityCertificateId, false, generation);
      if (!canonical) throw new Error("Chưa đọc lại được GCN đủ điều kiện canonical sau cập nhật.");
      // Certificate metadata affects master search filters and summary columns.
      // Re-fetch only after the selected artifact has a verified canonical readback.
      setMasterRefreshGeneration(current => current + 1);
    } catch (error) {
      const apiError = error as Error & { status?: number };
      if (apiError.status === 409 && !mutationAccepted) {
        try {
          await refreshBusinessEligibilityAfterMutation(selectedEligibilityCertificateId, false, generation);
        } catch {
          // Preserve the mutation conflict as the actionable error when refresh also fails.
        }
        const staleError = new Error("Dữ liệu GCN đủ điều kiện đã thay đổi. Hãy kiểm tra lại rồi lưu lại.") as Error & { status?: number };
        staleError.status = 409;
        throw staleError;
      }
      raiseBusinessEligibilityWriteFailure(error, mutationAccepted, "version");
    }
  }

  async function handleBusinessEligibilityPromote(expectedVersion: number) {
    if (!selectedEligibilityCertificateId || !expectedEligibilityDetailOwner || !eligibilityListOwner) {
      throw new Error("Chưa chọn GCN đủ điều kiện để cập nhật.");
    }
    const detailOwner = expectedEligibilityDetailOwner;
    const listOwner = eligibilityListOwner;
    const generation = certificateSelectionRef.current.eligibilityGeneration;
    const operation = JSON.stringify(["eligibility-promote", detailOwner, generation]);
    if (certificatePromotionsInFlight.current.has(operation)) return;
    certificatePromotionsInFlight.current.add(operation);
    let mutationAccepted = false;
    setEligibilityPromotionOwner(detailOwner);
    setEligibilityPromotionPending(true);
    setEligibilityPromotionFailure(null);
    try {
      await promoteBusinessEligibilityCurrent(
        selectedEligibilityCertificateId,
        expectedVersion,
        auth,
        useStubAuth,
        bearerToken,
      );
      mutationAccepted = true;
      const canonical = await refreshBusinessEligibilityAfterMutation(selectedEligibilityCertificateId, false, generation, undefined, true);
      if (!canonical) throw new Error("Chưa đọc lại được trạng thái hiện hành canonical của GCN đủ điều kiện.");
      setMasterRefreshGeneration(current => current + 1);
    } catch (error) {
      const apiError = error as Error & { status?: number };
      if (apiError.status === 409 && !mutationAccepted && selectedEligibilityCertificateId) {
        try {
          await refreshBusinessEligibilityAfterMutation(selectedEligibilityCertificateId, false, generation);
        } catch {
          // Keep the original promotion conflict as the actionable error.
        }
      }
      let resultError: unknown = error;
      try {
        raiseBusinessEligibilityWriteFailure(error, mutationAccepted, "promotion");
      } catch (classified) {
        resultError = classified;
      }
      if (isCurrentContext() && certificateOwnerRef.current.eligibilityList === listOwner && certificateSelectionRef.current.eligibilityGeneration === generation) {
        setEligibilityPromotionFailure({ owner: detailOwner, message: resultError instanceof Error ? resultError.message : "Không thể cập nhật GCN đủ điều kiện hiện hành." });
      }
      if (resultError instanceof CaseFieldMutationRecoveryError) throw resultError;
    } finally {
      certificatePromotionsInFlight.current.delete(operation);
      if (isCurrentContext() && certificateOwnerRef.current.eligibilityList === listOwner && certificateSelectionRef.current.eligibilityGeneration === generation) setEligibilityPromotionPending(false);
    }
  }

  async function handleGxpCertificatePromote(expectedVersion: number) {
    if (!selectedGxpCertificateId || !selectedResult || !gxpListOwner || !expectedGxpDetailOwner) {
      throw new Error("Chưa chọn giấy chứng nhận để cập nhật.");
    }
    const listOwner = gxpListOwner;
    const detailOwner = expectedGxpDetailOwner;
    const generation = certificateSelectionRef.current.gxpGeneration;
    const operation = JSON.stringify(["gxp-promote", detailOwner, generation]);
    if (certificatePromotionsInFlight.current.has(operation)) return;
    certificatePromotionsInFlight.current.add(operation);
    setGxpPromotionOwner(detailOwner);
    setGxpCertificatePromotionPending(true);
    setGxpPromotionFailure(null);
    let mutationAccepted = false;
    try {
      await promoteGxpCertificateCurrent(selectedGxpCertificateId, expectedVersion, auth, useStubAuth, bearerToken);
      mutationAccepted = true;
      const [detailPayload, listPayload] = await Promise.all([
        getGxpCertificateDetail(selectedGxpCertificateId, auth, useStubAuth, bearerToken),
        listSiteGxpCertificates(
          selectedResult.site_id,
          auth,
          useStubAuth,
          selectedResult.gxp_type,
          selectedResult.line_code,
          bearerToken,
          selectedResult.production_line_id,
        ),
      ]);
      if (!isCurrentContext() || certificateSelectionRef.current.gxpGeneration !== generation || certificateSelectionRef.current.gxpOwner !== listOwner || certificateSelectionRef.current.gxp !== selectedGxpCertificateId) return;
      assertGxpCertificateMutationReadback(selectedGxpCertificateId, selectedResult.site_id, selectedResult.gxp_type, detailPayload, listPayload.items, true);
      setGxpCertificateDetailOwner(detailOwner);
      setGxpCertificateDetail(detailPayload);
      setGxpCertificatesOwner(listOwner);
      setGxpCertificates(listPayload.items);
      // The canonical Certificate list/detail has been accepted by this owner.
      // Invalidate the master query instead of synthesizing status/expiry locally.
      setMasterRefreshGeneration(current => current + 1);
    } catch (error) {
      let resultError: unknown = error;
      try {
        raiseGxpCertificatePromotionFailure(error, mutationAccepted);
      } catch (classifiedError) {
        resultError = classifiedError;
      }
      if (isCurrentContext() && certificateOwnerRef.current.gxpList === listOwner && certificateSelectionRef.current.gxpGeneration === generation) {
        setGxpPromotionFailure({ owner: detailOwner, message: resultError instanceof Error ? resultError.message : "Không thể cập nhật chứng nhận hiện hành." });
      }
      if (resultError instanceof CaseFieldMutationRecoveryError) throw resultError;
    } finally {
      certificatePromotionsInFlight.current.delete(operation);
      if (isCurrentContext() && certificateOwnerRef.current.gxpList === listOwner && certificateSelectionRef.current.gxpGeneration === generation) setGxpCertificatePromotionPending(false);
    }
  }

  async function handleGxpCertificateLatestVersionUpdate(payload: CertificateLatestVersionUpsertRequest) {
    if (!selectedGxpCertificateId || !selectedResult || !gxpListOwner || !expectedGxpDetailOwner) {
      throw new Error("Chưa chọn giấy chứng nhận để cập nhật.");
    }
    const listOwner = gxpListOwner;
    const detailOwner = expectedGxpDetailOwner;
    const generation = certificateSelectionRef.current.gxpGeneration;
    let mutationAccepted = false;
    try {
      await upsertGxpCertificateLatestVersion(selectedGxpCertificateId, payload, auth, useStubAuth, bearerToken);
      mutationAccepted = true;
      const [detailPayload, listPayload] = await Promise.all([
        getGxpCertificateDetail(selectedGxpCertificateId, auth, useStubAuth, bearerToken),
        listSiteGxpCertificates(
          selectedResult.site_id,
          auth,
          useStubAuth,
          selectedResult.gxp_type,
          selectedResult.line_code,
          bearerToken,
          selectedResult.production_line_id,
        ),
      ]);
      if (!isCurrentContext() || certificateSelectionRef.current.gxpGeneration !== generation || certificateSelectionRef.current.gxpOwner !== listOwner || certificateSelectionRef.current.gxp !== selectedGxpCertificateId) return;
      assertGxpCertificateMutationReadback(selectedGxpCertificateId, selectedResult.site_id, selectedResult.gxp_type, detailPayload, listPayload.items);
      setGxpCertificateDetailOwner(detailOwner);
      setGxpCertificateDetail(detailPayload);
      setGxpCertificatesOwner(listOwner);
      setGxpCertificates(listPayload.items);
      setGxpCertificateDetailFailure(null);
      setMasterRefreshGeneration(current => current + 1);
    } catch (error) {
      const apiError = error as Error & { status?: number };
      if (apiError.status === 409 && !mutationAccepted) {
        try {
          const detailPayload = await getGxpCertificateDetail(selectedGxpCertificateId, auth, useStubAuth, bearerToken);
          if (!isCurrentContext() || certificateSelectionRef.current.gxpGeneration !== generation || certificateSelectionRef.current.gxpOwner !== listOwner || certificateSelectionRef.current.gxp !== selectedGxpCertificateId) return;
          setGxpCertificateDetailOwner(detailOwner);
          setGxpCertificateDetail(detailPayload);
          setGxpCertificateDetailFailure(null);
        } catch {
          // Preserve the mutation conflict as the actionable error when refresh also fails.
        }
        const staleError = new Error("Dữ liệu chứng nhận đã thay đổi. Hãy kiểm tra lại rồi lưu lại.") as Error & { status?: number };
        staleError.status = 409;
        throw staleError;
      }
      raiseGxpCertificateVersionWriteFailure(error, mutationAccepted);
    }
  }

  async function handleIssueGxpCertificate(payload: CertificateIssueRequest) {
    if (!selectedResult || !selectedCaseWorkspace || selectedHistory?.source_type !== "case") {
      throw new Error("Chưa chọn hồ sơ kiểm tra để cấp giấy chứng nhận.");
    }
    if (payload.case_id !== selectedCaseWorkspace.case_summary.id) {
      throw new Error("Ngữ cảnh hồ sơ cấp chứng nhận không còn hợp lệ.");
    }
    const operationOwner = caseOperationOwner.current;
    let certificateId = "";
    await runCaseFieldMutation(
      async () => { certificateId = (await issueGxpCertificate(selectedCaseWorkspace.case_summary.site_id, payload, auth, useStubAuth, bearerToken)).certificate_id; },
      async () => {
        const workspace = await refreshSelectedCaseWorkspace(payload.case_id, undefined, operationOwner);
        if (!workspace || !isCurrentCaseOperation(operationOwner)) return null;
        // Issuance creates a non-current Certificate candidate. After the
        // canonical Case readback, continue to its exact UUID for review.
        // The existing certificate-list/detail loaders verify membership and
        // identity before displaying it; promotion remains a separate action.
        if (!certificateId) {
          throw new Error("Phản hồi tạo GCN không có định danh Certificate để đối chiếu.");
        }
        setRequestedGxpCertificateId(certificateId);
        setSelectedFacilityTab("Giấy chứng nhận GxP");
        return workspace;
      },
    );
  }

  async function handleRecordNonissuanceDecision(payload: import("../types").CaseNonissuanceDecisionRecordRequest) {
    if (!selectedCaseWorkspace || selectedHistory?.source_type !== "case") throw new Error("Chưa chọn hồ sơ để ghi nhận quyết định.");
    const caseId = selectedCaseWorkspace.case_summary.id;
    const operationOwner = caseOperationOwner.current;
    try {
      const response = await recordCaseNonissuanceDecision(caseId, payload, auth, useStubAuth, bearerToken);
      if (!isCurrentCaseOperation(operationOwner) || response.case_id !== caseId) return { case_id: caseId, decision: null };
      return response;
    } catch (postError) {
      // A transport failure can follow a committed write. Read back the exact
      // Case only; never replay the append-only decision POST.
      try {
        const readback = await getCaseNonissuanceDecision(caseId, auth, useStubAuth, bearerToken);
        if (isCurrentCaseOperation(operationOwner) && readback.case_id === caseId
            && readback.decision?.decided_on === payload.decided_on
            && readback.decision.decision_reference === payload.decision_reference
            && readback.decision.explanation === payload.explanation) return readback;
      } catch {
        // Preserve the original POST failure and command recovery lock.
      }
      throw postError;
    }
  }

  async function handleLoadDocumentDetail(documentId: string): Promise<DocumentDetail> {
    return getDocumentDetail(documentId, auth, useStubAuth, bearerToken);
  }

  async function handleCreateDocument(
    caseId: string,
    item: ContextualDocumentAction,
    action: ContextualDocumentAction["actions"][number],
  ): Promise<void> {
    if (action.action_key !== "create" || !action.available) {
      throw new Error("Thao tác tạo tài liệu hiện không khả dụng.");
    }
    if (
      item.family_code !== "INSPECTION_KE_HOACH_KT" ||
      action.family_code !== item.family_code ||
      action.parent_scope !== "case" ||
      action.parent_id !== caseId ||
      action.create_http_method !== "POST" ||
      action.create_input_readiness !== "CANONICAL_INPUT_READY" ||
      action.create_endpoint !== `/cases/${caseId}/documents/inspection-ke-hoach-kt/render`
    ) {
      throw new Error("Backend chưa trả create contract KHKT đầy đủ hoặc ngữ cảnh đã thay đổi.");
    }
    if (
      inspectionPlanReadiness?.case_id !== caseId
      || inspectionPlanReadiness.family_code !== item.family_code
      || inspectionPlanReadiness.status !== "ready"
    ) {
      throw new Error("Backend chưa xác nhận runtime readiness cho Kế hoạch kiểm tra hiện tại.");
    }
    const operationOwner = caseOperationOwner.current;
    await renderCaseInspectionPlan(
      action.create_endpoint,
      {},
      auth,
      useStubAuth,
      bearerToken,
    );
    await refreshSelectedCaseWorkspace(caseId, undefined, operationOwner);
    await refreshSelectedFacilityWorkspace(caseId, operationOwner).catch(() => undefined);
  }

  async function handleOpenDocument(caseId: string, item: ContextualDocumentAction, isCurrentDocument?: () => boolean): Promise<void> {
    if (!item.document_id) {
      throw new Error("Tài liệu chưa có binary hiện hành để mở.");
    }
    const openingContext = documentContextRef.current;
    if (openingContext.context !== selectedContext || openingContext.historyId !== caseId
      || (item.parent_scope === "case" ? item.parent_id !== caseId : item.parent_id !== openingContext.cycleId)) {
      throw new Error("Ngữ cảnh tài liệu đã thay đổi.");
    }
    let response: Awaited<ReturnType<typeof openCaseDocumentCurrentContent>>;
    if (item.parent_scope === "case") {
      response = await openCaseDocumentCurrentContent(item.parent_id, item.document_id, auth, useStubAuth, bearerToken);
    } else if (item.parent_scope === "capa_cycle") {
      response = await openCapaCycleDocumentCurrentContent(caseId, item.parent_id, item.document_id, auth, useStubAuth, bearerToken);
    } else {
      throw new Error("Phạm vi sở hữu tài liệu chưa được hỗ trợ để mở.");
    }
    if (documentContextRef.current !== openingContext || (isCurrentDocument && !isCurrentDocument())) return;
    const { blob } = response;
    const objectUrl = URL.createObjectURL(blob);
    window.open(objectUrl, "_blank", "noopener");
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  }

  async function handleCreateChangeRequestSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedResult || !workspace || !createChangeRequestOwnerKey || createChangeRequestAction?.readiness_status !== "available" || createChangeRequestWrites.current.has(createChangeRequestOwnerKey)) return;
    const key = createChangeRequestOwnerKey;
    const token = {};
    const caseOwner = caseOperationOwner.current;
    const siteId = selectedResult.site_id;
    createChangeRequestWrites.current.set(key, token);
    setCreateChangeRequestPhases(current => ({ ...current, [key]: "pending" }));
    setCreateChangeRequestPending(true);
    setCreateChangeRequestError(null);
    const payload: ChangeRequestCreateRequest = {
      scope_label: createChangeRequestDraft.scopeLabel.trim() || null,
      description: createChangeRequestDraft.description.trim() || null,
      submitted_on: createChangeRequestDraft.submittedOn || null,
      requester_name: createChangeRequestDraft.requesterName.trim() || null,
    };
    let changeWorkspace: Awaited<ReturnType<typeof getChangeRequestWorkspace>> | null = null;
    let keepReview = false;
    try {
      let changeRequestId: string | null = null;
      await runCaseFieldMutation(
        async () => { changeRequestId = (await createChangeRequest(siteId, payload, auth, useStubAuth, bearerToken)).change_request_id; },
        async () => {
          if (!isCurrentCaseOperation(caseOwner) || !changeRequestId) return null;
          const result = await getChangeRequestWorkspace(changeRequestId, auth, useStubAuth, bearerToken);
          if (!isCurrentCaseOperation(caseOwner)) return null;
          if (result.id !== changeRequestId || result.site_id !== siteId) throw new Error("Workspace không khớp yêu cầu thay đổi và cơ sở đã tạo.");
          const facilityWorkspace = await refreshSelectedFacilityWorkspace(changeRequestId, caseOwner);
          if (!facilityWorkspace || !isCurrentCaseOperation(caseOwner)) return null;
          changeWorkspace = result;
          return result;
        },
      );
      if (!isCurrentCaseOperation(caseOwner) || !changeWorkspace || !changeRequestId) return;
      setSelectedChangeRequestWorkspace(changeWorkspace);
      setChangeRequestWorkspaceError(null);
      setSelectedFacilityTab(DEFAULT_FACILITY_TAB);
      setSelectedHistoryId(changeRequestId);
      setActiveTab("Đề nghị");
      resetCreateChangeRequestState();
    } catch (error) {
      keepReview = error instanceof CaseFieldMutationRecoveryError;
      if (keepReview) setCreateChangeRequestPhases(current => ({ ...current, [key]: "review" }));
      if (isCurrentCaseOperation(caseOwner)) {
        setCreateChangeRequestError(error instanceof Error ? error.message : "Không tạo được yêu cầu thay đổi.");
        setCreateChangeRequestPending(false);
      }
    } finally {
      if (!keepReview && createChangeRequestWrites.current.get(key) === token) {
        createChangeRequestWrites.current.delete(key);
        setCreateChangeRequestPhases(current => { const next = { ...current }; delete next[key]; return next; });
      }
    }
  }

  async function handleCreateInspectionCaseSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const operationOwner = caseOperationOwner.current;
    const key = reassessmentOperationKey;
    if (!reassessmentDialogOpen || !reassessmentIntent || !selectedResult || !workspace
      || createReassessmentAction?.readiness_status !== "available" || !key
      || facilityCommandRegistry.state(key) !== "idle") return;
    const command = facilityCommandRegistry.acquire(key);
    if (!command) return;
    const submittedStandard = applicableStandardInput.trim();
    reassessmentSubmittedDrafts.current.set(key, submittedStandard);
    setCreateInspectionCasePending(true);
    setCreateInspectionCaseError(null);
    let keepReview = false;
    let createdCaseId: string | null = null;
    try {
      await runCaseFieldMutation(
        async () => {
          const created = await createInspectionCase(
            selectedResult.site_id,
            {
              gxp_type: selectedResult.gxp_type ?? "",
              line_code: selectedResult.line_code ?? null,
              production_line_id: selectedResult.production_line_id,
              applicable_standard: submittedStandard || null,
              source_case_id: reassessmentIntent.sourceCaseId,
            },
            auth,
            useStubAuth,
            bearerToken,
          );
          if (!created.case_id) throw new Error("Phản hồi tạo hồ sơ không có Case UUID để đối chiếu.");
          createdCaseId = created.case_id;
        },
        async () => {
          if (!createdCaseId) return null;
          return refreshWorkspaceAfterCreate(createdCaseId, operationOwner);
        },
      );
      if (isCurrentCaseOperation(operationOwner)) resetCreateInspectionCaseState();
    } catch (error) {
      keepReview = error instanceof CaseFieldMutationRecoveryError;
      if (keepReview) facilityCommandRegistry.requireReview(key, command);
      if (isCurrentCaseOperation(operationOwner)) {
        setCreateInspectionCaseError(error instanceof Error ? error.message : "Không tạo được hồ sơ tái đánh giá.");
        setCreateInspectionCasePending(false);
      }
    } finally {
      if (!keepReview) {
        facilityCommandRegistry.release(key, command);
        reassessmentSubmittedDrafts.current.delete(key);
      }
      if (isCurrentCaseOperation(operationOwner)) setCreateInspectionCasePending(false);
    }
  }

  if (statusError) {
    return <ErrorState message={statusError} />;
  }
  if (!canLoadSecureApi) {
    return <EmptyState title="Cần đăng nhập" description="Đăng nhập để dùng Tra cứu trên authenticated API thật." />;
  }
  return (
    <section className="page-section search-page legacy-search-page">
      <div className="search-workspace search-workspace-split search-master-history">
        <div className="legacy-master-pane">
        {quarantinedHistoricalCertificateLegacyIds.length > 0 && (
          <p role="status" className="search-historical-certificate-warning">
            Cảnh báo dữ liệu lịch sử: {quarantinedHistoricalCertificateLegacyIds.length} giấy chứng nhận
            (ID {quarantinedHistoricalCertificateLegacyIds.join(", ")}) có liên kết hồ sơ kiểm tra
            khác cơ sở. Các giấy này được cách ly khỏi kết quả chứng nhận hiện hành;
            dữ liệu gốc không thay đổi và thao tác nghiệp vụ vẫn bị chặn.
          </p>
        )}
        <FacilityTable
          filters={{
            facilityName,
            certificateScope,
          }}
          hasMore={hasMoreResults}
          error={resultsError}
          hiddenFilters={{
            generalQuery,
            province,
            changeRequestStates,
            certificateState,
            certificateExpiringWithinDays,
          }}
          loading={resultsLoading}
          onFilterChange={updateFilter}
          onGxpTypeChange={(value) => updateFilter("gxpType", value)}
          onReachEnd={loadMoreResults}
          onSelect={selectResultFromTable}
          rows={results}
          selectedResultKey={visibleSelectedResultKey}
          selectedGxpType={gxpType}
        />
        </div>
        <FacilityHistoryPane
          rows={workspace?.history ?? []}
          selectedHistoryId={selectedHistoryId}
          hasSelection={Boolean(selectedResult)}
          loading={Boolean(selectedResult) && (workspaceLoading || !workspace)}
          error={deepLinkError ?? (selectedResult && !workspaceLoading ? workspaceError : null)}
          onSelect={(historyId) => {
            if (returnQueue && historyId !== selectedHistoryId) setActiveTab(DEFAULT_EVENT_TAB);
            if (historyId !== selectedHistoryId) {
              if (documentHint) setActiveTab(DEFAULT_EVENT_TAB);
              documentIntent.current.pending = false;
              setDocumentHint(null);
              setVerifiedDocumentIntent(null);
            }
            setHistoryResolution("none");
            setDeepLinkError(null);
            setSelectedHistoryId(historyId);
            setSelectedFacilityTab("Các đợt kiểm tra & thay đổi");
          }}
        />
      </div>

      {reassessmentDialogOpen ? (
        <ReassessmentDialog>
            <header className="panel-header reassessment-dialog-header">
              <div>
                <h2 id="reassessment-dialog-title">Tạo hồ sơ tái đánh giá</h2>
                <p>{createReassessmentAction.detail}</p>
              </div>
            </header>
            <dl className="detail-grid compact-detail-grid reassessment-context-grid">
              <div>
                <dt>Cơ sở</dt>
                <dd>{selectedResult.facility_name}</dd>
              </div>
              <div>
                <dt>GxP</dt>
                <dd>{selectedResult.gxp_type ?? "Chưa chọn"}</dd>
              </div>
              <div>
                <dt>Dây chuyền</dt>
                <dd>{selectedResult.line_code ?? "Toàn cơ sở"}</dd>
              </div>
              <div className="reassessment-source-context">
                <dt>Hồ sơ nguồn</dt>
                <dd>{reassessmentIntent?.sourceCaseId ? `${reassessmentIntent.sourceReference ?? "Chưa có tham chiếu"} (${reassessmentIntent.sourceCaseId})` : "Không chọn hồ sơ nguồn"}</dd>
              </div>
            </dl>
            <form className="stack-form reassessment-form" onSubmit={handleCreateInspectionCaseSubmit}>
              <label className="reassessment-form-field">
                <span>Tiêu chuẩn áp dụng</span>
                <input
                  aria-label="Tiêu chuẩn áp dụng"
                  disabled={createInspectionCasePending}
                  readOnly={reassessmentPhase !== "idle"}
                  name="applicable_standard"
                  onChange={(event) => { if (reassessmentPhase === "idle") setApplicableStandardInput(event.target.value); }}
                  value={applicableStandardInput}
                />
              </label>
              {createInspectionCaseError ? (
                <p className="form-error" role="alert">
                  {createInspectionCaseError}
                </p>
              ) : null}
              {reassessmentPhase === "review" ? <p className="workspace-note" role="status">Chưa xác minh kết quả tạo hồ sơ tái đánh giá. Giữ nguyên tiêu chuẩn đã gửi để sao chép và đối chiếu Case canonical; không hủy hoặc tạo lại.</p> : null}
              <div className="panel-actions reassessment-dialog-actions">
                <button disabled={createInspectionCasePending || reassessmentPhase !== "idle" || createReassessmentAction?.readiness_status !== "available"} type="submit">
                  {createInspectionCasePending ? "Đang tạo..." : "Tạo hồ sơ tái đánh giá"}
                </button>
                <button disabled={createInspectionCasePending || reassessmentPhase !== "idle"} onClick={closeReassessmentDialog} type="button">
                  Hủy
                </button>
              </div>
            </form>
        </ReassessmentDialog>
      ) : null}

      {changeRequestDialogOpen ? (
        <div className="dialog-backdrop" role="presentation">
          <section aria-labelledby="change-request-dialog-title" aria-modal="true" className="panel reassessment-dialog" role="dialog">
            <header className="panel-header reassessment-dialog-header">
              <div>
                <h2 id="change-request-dialog-title">Tạo yêu cầu thay đổi</h2>
                <p>{createChangeRequestAction?.detail}</p>
              </div>
            </header>
            <form className="stack-form reassessment-form" onSubmit={handleCreateChangeRequestSubmit}>
              <label><span>Phạm vi</span><input aria-label="Phạm vi yêu cầu thay đổi" disabled={createChangeRequestPending} onChange={(event) => setCreateChangeRequestDraft((current) => ({ ...current, scopeLabel: event.target.value }))} value={createChangeRequestDraft.scopeLabel} /></label>
              <label><span>Ngày đề nghị</span><input aria-label="Ngày tạo yêu cầu thay đổi" disabled={createChangeRequestPending} onChange={(event) => setCreateChangeRequestDraft((current) => ({ ...current, submittedOn: event.target.value }))} type="date" value={createChangeRequestDraft.submittedOn} /></label>
              <label><span>Đơn vị/người đề nghị</span><input aria-label="Người tạo yêu cầu thay đổi" disabled={createChangeRequestPending} onChange={(event) => setCreateChangeRequestDraft((current) => ({ ...current, requesterName: event.target.value }))} value={createChangeRequestDraft.requesterName} /></label>
              <label><span>Mô tả</span><textarea aria-label="Mô tả yêu cầu thay đổi" disabled={createChangeRequestPending} onChange={(event) => setCreateChangeRequestDraft((current) => ({ ...current, description: event.target.value }))} value={createChangeRequestDraft.description} /></label>
              {createChangeRequestError || createChangeRequestPhase === "review" ? <p className="form-error" role="alert">{createChangeRequestError ?? "Chưa xác minh kết quả tạo. Không gửi lại; tải lại hồ sơ để kiểm tra."}</p> : null}
              <div className="panel-actions reassessment-dialog-actions">
                <button disabled={createChangeRequestPending || createChangeRequestPhase === "pending" || createChangeRequestPhase === "review"} type="submit">{createChangeRequestPending ? "Đang tạo..." : "Tạo yêu cầu thay đổi"}</button>
                <button disabled={createChangeRequestPending} onClick={closeChangeRequestDialog} type="button">Hủy</button>
              </div>
            </form>
          </section>
        </div>
      ) : null}

      <div className="search-detail-area">
        <aside aria-label="Thao tác và thông tin cơ sở" className="search-context-actions">
          <ActionCard
            actions={workspaceLoading || workspaceError || deepLinkError || !selectedResult
              || (workspace && workspace.history.length > 0 && !selectedHistory) ? undefined : workspace?.action_readiness}
            onActionSelect={(actionKey) => {
              if (actionKey !== "create_reassessment_case" && actionKey !== "create_change_request"
                && actionKey !== "create_company" && actionKey !== "create_site" && actionKey !== "create_production_line" && actionKey !== "create_initial_case") {
                return;
              }
              if (actionKey === "create_company" || actionKey === "create_site" || actionKey === "create_production_line" || actionKey === "create_initial_case") {
                setSelectedActionKey((current) => current === actionKey ? null : actionKey);
                return;
              }
              if (actionKey === "create_reassessment_case") {
                if (reassessmentDialogOpen && reassessmentPhase !== "idle") return;
                const sourceCaseId = selectedHistory?.source_type === "case" ? selectedHistory.id : null;
                const key = JSON.stringify(["reassessment.create", accessGeneration, selectedResult?.site_id, selectedContext, sourceCaseId]);
                if (facilityCommandRegistry.state(key) !== "idle") {
                  setApplicableStandardInput(reassessmentSubmittedDrafts.current.get(key) ?? "");
                }
                setReassessmentIntent(selectedActionKey === actionKey ? null : {
                  context: selectedContext, historyId: selectedHistory?.id ?? null,
                  sourceCaseId,
                  sourceReference: selectedHistory?.reference_code ?? null,
                });
              }
              setSelectedActionKey((current) => (current === actionKey ? null : actionKey));
              setCreateInspectionCaseError(null);
              setCreateChangeRequestError(null);
            }}
            onActionButtonRef={(actionKey, element) => {
              if (actionKey === "create_reassessment_case") {
                reassessmentTriggerRef.current = element;
              }
            }}
            selectedActionKey={selectedActionKey}
          />
          <div className="search-context-links">
            {returnQueue && <Link className="text-link" target={reportReturn?.startsWith("/workflow?") ? "_blank" : undefined} rel={reportReturn?.startsWith("/workflow?") ? "noopener noreferrer" : undefined} to={reportReturn?.startsWith("/workflow?") && location.state?.caseReportCaseId === selectedHistoryId && new URLSearchParams(reportReturn.slice("/workflow?".length)).get("queue") === returnQueue ? reportReturn : `/workflow?queue=${returnQueue}`}>Quay lại hàng đợi</Link>}
            {reportReturn && location.state?.caseReportCaseId === selectedHistoryId && selectedHistory?.source_type === "case" && <Link className="text-link" to={reportReturn} target="_blank" rel="noopener noreferrer">Mở lại báo cáo hồ sơ (tab mới)</Link>}
            {certificateReportReturn && selectedFacilityTab === "Giấy chứng nhận GxP" && <Link className="text-link" to={certificateReportReturn} target="_blank" rel="noopener noreferrer">{certificateReportReturn.startsWith("/workflow?") ? "Mở lại GCN sắp hết hạn (tab mới)" : "Mở lại báo cáo GCN (tab mới)"}</Link>}
            {selectedHistory?.source_type === "case" && <Link className="text-link" target="_blank" rel="noopener noreferrer" to={`/documents/cases/${encodeURIComponent(selectedHistory.id)}`}>Mở danh mục tài liệu (tab mới)</Link>}
          </div>
          {selectedResult && selectedContext && !deepLinkError ? <details className="selected-facility-reading" key={selectedContext}>
            <summary>Tên và phạm vi đầy đủ</summary>
            <dl>
              <dt>Tên cơ sở</dt><dd>{selectedResult.facility_name}</dd>
              <dt>Phạm vi trong danh sách tra cứu</dt><dd>{selectedResult.certificate_scope_summary ?? "Chưa có"}</dd>
            </dl>
          </details> : null}
        </aside>
          <InitialCaseCreationDialog
            open={selectedActionKey === "create_initial_case"}
            siteId={selectedResult?.site_id ?? null}
            auth={auth}
            useStubAuth={useStubAuth}
            bearerToken={bearerToken}
            accessGeneration={accessGeneration}
            onClose={() => setSelectedActionKey(null)}
            onVerifiedOpen={(caseId) => navigate(`/cases/${encodeURIComponent(caseId)}`, { replace: false })}
          />
          <PhysicalLineCreationDialog
            open={selectedActionKey === "create_production_line"}
            siteId={selectedResult?.site_id ?? null}
            action={workspace?.action_readiness.find((item) => item.action_key === "create_production_line") ?? null}
            auth={auth}
            useStubAuth={useStubAuth}
            bearerToken={bearerToken}
            accessGeneration={accessGeneration}
            onClose={() => setSelectedActionKey(null)}
          />
          <CompanySiteCreationDialog
            auth={auth}
            bearerToken={bearerToken}
            companyAction={workspace?.action_readiness.find((item) => item.action_key === "create_company") ?? null}
            onClose={() => setSelectedActionKey(null)}
            onSiteVerified={(siteId) => navigate(`/search?site_id=${encodeURIComponent(siteId)}`, { replace: false })}
            ownerIdentity={JSON.stringify(["catalog-create", auth.username, auth.role, accessGeneration, useStubAuth])}
            openAction={selectedActionKey === "create_company" || selectedActionKey === "create_site" ? selectedActionKey : null}
            siteAction={workspace?.action_readiness.find((item) => item.action_key === "create_site") ?? null}
            useStubAuth={useStubAuth}
          />
        {!resultsLoading && resultsTotalCount === 0 ? (
          <EmptyState title="Không có kết quả" description="Không tìm thấy cơ sở phù hợp với bộ lọc hiện tại." />
        ) : null}

        {resultsTotalCount > 0 && !deepLinkError && workspaceError && !workspaceLoading ? (
          <section className="panel panel-tight">
            <EmptyState title="Chưa tải được workspace" description="Chưa tải được chi tiết. Bản nháp cùng ngữ cảnh được giữ trong khi workspace bị ẩn." />
            <button type="button" onClick={() => { void refreshSelectedFacilityWorkspace(selectedHistoryId).catch(() => undefined); }}>Tải lại workspace</button>
          </section>
        ) : null}
        {resultsTotalCount > 0 && !deepLinkError && (workspaceLoading || (!workspace && !workspaceError)) ? (
          <section className="panel panel-tight facility-workspace-panel">
            <EmptyState title="Đang tải workspace" description="Đang đồng bộ ngữ cảnh cơ sở, dây chuyền và chứng nhận hiện hành." />
          </section>
        ) : null}
        {resultsTotalCount > 0 && retainedWorkspace ? (
          <div className="retained-facility-workspace" hidden={!workspace} inert={!workspace}>
            <CaseDraftSession identity={selectedContext && selectedHistory ? JSON.stringify([selectedContext, selectedHistory.source_type, selectedHistory.id]) : null} facilityIdentity={selectedContext && selectedResult ? JSON.stringify([accessGeneration, useStubAuth, selectedResult.site_id]) : null} facilityRegistry={facilityCommandRegistry} commandRegistry={caseCommandRegistry}>
            <ApprovalMutationContext.Provider value={{
              pending: approvalPhase === "pending", requiresReview: approvalPhase === "review",
              submitted: approvalKey && approvalPhase ? approvalWrites.current.get(approvalKey) : undefined,
            }}>
            <FacilityWorkspaceTabs
              documentNavigationKey={verifiedDocumentIntent && selectedCaseWorkspace
                && verifiedDocumentIntent.context === selectedContext && verifiedDocumentIntent.caseId === selectedHistoryId
                && verifiedDocumentIntent.generation === accessGeneration && verifiedDocumentIntent.step === activeTab
                && (verifiedDocumentIntent.cycleId === null || verifiedDocumentIntent.cycleId === selectedRemediationCycleId)
                && selectedCaseWorkspace.contextual_document_actions.some(item => item.checklist_key === verifiedDocumentIntent.key
                  && item.document_id === verifiedDocumentIntent.documentId && item.parent_scope === verifiedDocumentIntent.parentScope
                  && item.parent_id === verifiedDocumentIntent.parentId)
                && resolveDocumentWorkspace(selectedCaseWorkspace, verifiedDocumentIntent.caseId, verifiedDocumentIntent.key)
                ? verifiedDocumentIntent.key : null}
              activeEventTab={activeTab}
              caseWorkspace={selectedCaseWorkspace}
              caseWorkspaceError={caseWorkspaceError?.historyId === selectedHistoryId ? caseWorkspaceError.message : null}
              caseWorkspaceLoading={caseWorkspaceLoading}
              changeRequestWorkspace={selectedChangeRequestWorkspace}
              changeRequestWorkspaceError={changeRequestWorkspaceError?.historyId === selectedHistoryId ? changeRequestWorkspaceError.message : null}
              changeRequestWorkspaceLoading={changeRequestWorkspaceLoading}
              changeRequestMutations={{
                onUpdateHeader: handleChangeRequestHeaderUpdate,
                onCreateDetail: handleChangeRequestDetailCreate,
                onUpdateDetail: handleChangeRequestDetailUpdate,
                onUpsertApproval: handleChangeApprovalUpsert,
                onTransition: handleChangeRequestTransition,
                onIssueBusinessEligibilitySuccessor: handleChangeRequestBusinessEligibilitySuccessorIssue,
                onIssueCertificateSuccessor: handleChangeRequestCertificateSuccessorIssue,
                onPromoteIssuedBusinessEligibility: handleChangeRequestIssuedBusinessEligibilityPromote,
                onPromoteIssuedCertificate: handleChangeRequestIssuedCertificatePromote,
                onLoadIssuedCertificate: handleChangeRequestIssuedCertificateLoad,
                onEditIssuedCertificate: handleChangeRequestIssuedCertificateEdit,
                onLoadIssuedBusinessEligibility: handleChangeRequestIssuedBusinessEligibilityLoad,
                onEditIssuedBusinessEligibility: handleChangeRequestIssuedBusinessEligibilityEdit,
              }}
              eligibilityCertificateDetail={visibleEligibilityCertificateDetail}
              gxpVersionHistory={gxpVersionHistory}
              eligibilityVersionHistory={eligibilityVersionHistory}
              eligibilitySourceEvidence={eligibilitySourceEvidence}
              gxpDocumentMetadata={gxpDocumentMetadata}
              eligibilityDocumentMetadata={eligibilityDocumentMetadata}
              eligibilityCertificateDetailError={eligibilityCertificateDetailError}
              eligibilityCertificateDetailLoading={visibleEligibilityCertificateDetailLoading}
              eligibilityCertificates={visibleEligibilityCertificates}
              eligibilityCertificatesError={visibleEligibilityCertificatesError}
              eligibilityCertificatesLoading={visibleEligibilityCertificatesLoading}
              eligibilityIssueReadiness={visibleEligibilityIssueReadiness}
              eligibilityBasisCertificates={visibleEligibilityBasisCertificates}
              eligibilityBasisLoading={visibleEligibilityBasisLoading}
              eligibilityBasisError={visibleEligibilityBasisError}
              eligibilityPromotionError={eligibilityPromotionError}
              eligibilityPromotionPending={visibleEligibilityPromotionPending}
              gxpCertificateDetail={visibleGxpCertificateDetail}
              gxpCertificateDetailError={gxpCertificateDetailError}
              gxpCertificateDetailLoading={visibleGxpCertificateDetailLoading}
              gxpCertificatePromotionError={gxpCertificatePromotionError}
              gxpCertificatePromotionPending={visibleGxpCertificatePromotionPending}
              gxpCertificates={visibleGxpCertificates}
              gxpCertificatesError={visibleGxpCertificatesError}
              gxpCertificatesLoading={visibleGxpCertificatesLoading}
              onEligibilityCertificateSelect={(certificateId) => {
                if (!eligibilityListOwner) return;
                setSelectedEligibilityCertificateOwner(eligibilityListOwner);
                setSelectedEligibilityCertificateId(certificateId);
              }}
              onIssueBusinessEligibility={handleIssueBusinessEligibility}
              onEligibilityCertificateEditLatestVersion={handleBusinessEligibilityLatestVersionUpdate}
              onEligibilityCertificatePromote={handleBusinessEligibilityPromote}
              onEventTabChange={(tab) => {
                documentIntent.current.pending = false;
                setDocumentHint(null);
                setVerifiedDocumentIntent(null);
                setActiveTab(tab);
              }}
              onFacilityTabChange={setSelectedFacilityTab}
              onGxpCertificateSelect={(certificateId) => {
                setRequestedGxpCertificateId(null);
                if (!gxpListOwner) return;
                setSelectedGxpCertificateOwner(gxpListOwner);
                setSelectedGxpCertificateId(certificateId);
              }}
              onNavigateCaseCertificate={(certificateId) => {
                // Navigation only. The certificate list/detail requests verify
                // the canonical UUID in this facility context before display.
                setRequestedGxpCertificateId(certificateId);
                setSelectedFacilityTab("Giấy chứng nhận GxP");
              }}
              onOpenGxpCertificateOwningCase={(caseId, certificateId, siteId) => {
                // Navigation only. CaseDirectOpen independently verifies canonical Certificate ↔ Site ↔ Case.
                if (!caseId || !certificateId || !siteId) return;
                navigate(`/cases/${encodeURIComponent(caseId)}?${new URLSearchParams({
                  source_certificate_id: certificateId, source_site_id: siteId,
                })}`);
              }}
              onGxpCertificatePromote={handleGxpCertificatePromote}
              onGxpCertificateEditLatestVersion={handleGxpCertificateLatestVersionUpdate}
              onIssueCertificate={handleIssueGxpCertificate}
              onRecordNonissuanceDecision={handleRecordNonissuanceDecision}
              onCaseApplicationSave={handleCaseApplicationSave}
              onCaseAssessmentSave={handleCaseAssessmentSave}
              onAssessCapaCycle={handleAssessCapaCycle}
              onCreateCapaCycle={handleCreateCapaCycle}
              onInspectionOutcomeSave={handleInspectionOutcomeSave}
              onInspectionPeriodSegmentsSave={handleInspectionPeriodSegmentsSave}
              onCreateApprovalSubmission={handleCreateApprovalSubmission}
              onCompleteApprovalSubmission={handleCompleteApprovalSubmission}
              onBindApprovalDocument={handleBindApprovalDocument}
              onReadApprovalDocuments={handleReadApprovalDocuments}
              onApprovalDocumentsConfirmed={handleApprovalDocumentsConfirmed}
              onOpenApprovalDocument={handleOpenApprovalDocument}
              onTransitionCase={handleCaseTransition}
              onFinalizeInspectionOutcome={handleFinalizeInspectionOutcome}
              onInspectionTeamSave={handleInspectionTeamSave}
              onLoadInspectionTeamIdentityOptions={handleLoadInspectionTeamIdentityOptions}
              onEvaluationScopeSave={handleEvaluationScopeSave}
              onInspectionPlanSave={handleInspectionPlanSave}
              inspectionPlanReadiness={inspectionPlanReadiness}
              onRetryInspectionPlanReadiness={() => setInspectionPlanReadinessRetry(current => current + 1)}
              onCreateDocument={handleCreateDocument}
              onLoadDocumentDetail={handleLoadDocumentDetail}
              onOpenDocument={handleOpenDocument}
              onResolveInspectionFolder={handleResolveInspectionFolder}
              accessGeneration={canLoadSecureApi ? accessGeneration : null}
              onSelectedRemediationCycleChange={setSelectedRemediationCycleId}
              onSubmitCapaCycle={handleSubmitCapaCycle}
              onUpdateCapaCycle={handleUpdateCapaCycle}
              selectedEligibilityCertificateId={selectedEligibilityCertificateId}
              selectedFacilityTab={selectedFacilityTab}
              selectedGxpCertificateId={selectedGxpCertificateId}
              selectedHistory={selectedHistory}
              selectedRemediationCycleId={selectedRemediationCycleId}
              summary={retainedWorkspace.summary}
              profileActions={profileDrafts && workspace && selectedContext && selectedResult?.site_id === workspace.summary.site_id
                ? <ProfileCorrectionActions key={selectedContext} access={access} siteId={selectedResult.site_id}
                    drafts={profileDrafts} onReadback={applyProfileReadback} /> : undefined}
            />
            </ApprovalMutationContext.Provider>
            </CaseDraftSession>
            {selectedHistory?.source_type === "case" && canLoadSecureApi ? (
              <QdKtCaseReadinessPanel
                key={`${selectedHistory.id}:${accessGeneration}`}
                caseId={selectedHistory.id}
                auth={auth}
                useStubAuth={useStubAuth}
                bearerToken={bearerToken ?? null}
                accessGeneration={accessGeneration}
              />
            ) : null}
          </div>
        ) : null}
      </div>
    </section>
  );
}
