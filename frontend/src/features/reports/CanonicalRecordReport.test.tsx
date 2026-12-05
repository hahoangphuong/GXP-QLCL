import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ApiAccess } from "../../App";
import { getCertificateReport, getChangeRequestReport, getGxpCertificateDetail, getGxpCertificateVersionHistory } from "../../lib/api";
import { CanonicalRecordReport } from "./CanonicalRecordReport";
import { ReportRecordDetail } from "./ReportRecordDetail";
import { reportReturnLocation } from "./reportReturnLocation";

vi.mock("../../lib/api", () => ({
  getCertificateReport: vi.fn(), getChangeRequestReport: vi.fn(),
  getGxpCertificateDetail: vi.fn(), getGxpCertificateVersionHistory: vi.fn(),
}));

const access: ApiAccess = {
  auth: { username: "reader", role: "reader" }, useStubAuth: true,
  bearerToken: null, canLoadSecureApi: true, accessGeneration: 1,
};
const cert = {
  certificate_id: "cert-uuid", result_key: "site-uuid:GMP:facility_wide:", certificate_version_id: "version-uuid", site_id: "site-uuid",
  case_id: null, production_line_id: null, line_code: null, facility_name: "Cơ sở GMP",
  company_name: "Công ty A", gxp_type: "GMP", certificate_number: "GCN-123",
  issue_date: "2026-01-01", expiry_date: "2026-12-31", lifecycle_state: "GRANTED", status: "active",
};
const change = {
  change_request_id: "change-uuid", site_id: "site-uuid", legacy_change_request_id: 123,
  facility_name: "Cơ sở GMP", company_name: "Công ty A", scope_label: "Đổi tên",
  description: "Thay đổi", submitted_on: "2026-01-01", requester_name: null, state: "received",
};

beforeEach(() => {
  vi.mocked(getCertificateReport).mockReset().mockResolvedValue({ items: [cert], total_count: 1, limit: 100, offset: 0 });
  vi.mocked(getChangeRequestReport).mockReset().mockResolvedValue({ items: [change], total_count: 1, limit: 100, offset: 0 });
});

describe("canonical record report workflow", () => {
  it("keeps applied expiry filters and page through metadata navigation and browser history", async () => {
    const origin = "/workflow?queue=expiring&gxp_type=GMP&expiry_days=30&number=GCN&q=facility&offset=100";
    vi.mocked(getCertificateReport).mockResolvedValue({ items: [cert], total_count: 101, limit: 100, offset: 100 });
    function Destination() {
      const location = useLocation();
      const navigate = useNavigate();
      return <><output aria-label="Nguồn danh mục">{reportReturnLocation(location.state, "certificates")}</output>
        <button onClick={() => navigate(-1)}>Back</button></>;
    }
    render(<MemoryRouter initialEntries={[origin]}><Routes>
      <Route path="/workflow" element={<CanonicalRecordReport access={access} kind="certificates" urlState returnQueue="expiring" />} />
      <Route path="/documents/certificates/:certificateId" element={<Destination />} />
    </Routes></MemoryRouter>);
    fireEvent.click(await screen.findByRole("link", { name: "Xem metadata" }));
    expect(screen.getByLabelText("Nguồn danh mục")).toHaveTextContent(origin);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByText("Trang 2 / 2")).toBeInTheDocument();
    expect(screen.getByLabelText("GCN hết hạn trong")).toHaveValue("30");
    expect(screen.getByLabelText("Tìm kiếm")).toHaveValue("facility");
    expect(getCertificateReport).toHaveBeenLastCalledWith(
      expect.objectContaining({ gxp_type: "GMP", expiry_days: "30", number: "GCN", q: "facility", offset: 100 }),
      access.auth, true, null,
    );
  });

  it.each(["GSP", "GDP"])("returns from %s detail to the applied report filters and page", async gxp => {
    const origin = `/reports?report=certificates&gxp_type=${gxp}&expiry_days=30&q=facility&offset=100`;
    vi.mocked(getCertificateReport).mockResolvedValue({
      items: [{ ...cert, gxp_type: gxp, result_key: `site-uuid:${gxp}:facility_wide:` }],
      total_count: 101, limit: 100, offset: 100,
    });
    vi.mocked(getGxpCertificateDetail).mockReset().mockResolvedValue({
      ...cert, certificate_type: gxp, row_version: 1, production_line_code: null,
      production_line_identity_state: "facility_wide", issuance_basis: "legacy_import",
      latest_flag: true, applicable_standard: null, issuing_authority: null,
      address: null, company_legal_address: null, scope_summary: null, scopes: [],
      limitation_text: null, source_description: null, action_readiness: [],
    });
    vi.mocked(getGxpCertificateVersionHistory).mockReset().mockRejectedValue(new Error("Fixture has no version history"));
    render(<MemoryRouter initialEntries={[origin]}><Routes>
      <Route path="/reports" element={<CanonicalRecordReport access={access} kind="certificates" urlState />} />
      <Route path="/reports/certificates/:certificateId" element={<ReportRecordDetail access={access} kind="certificates" />} />
    </Routes></MemoryRouter>);
    fireEvent.click(await screen.findByRole("link", { name: "GCN-123" }));
    expect(await screen.findByRole("heading", { name: `Chi tiết GCN ${gxp}` })).toBeInTheDocument();
    expect(getGxpCertificateDetail).toHaveBeenCalledExactlyOnceWith("cert-uuid", access.auth, true, null);
    const back = screen.getByRole("link", { name: "Quay lại Báo cáo" });
    expect(back).toHaveAttribute("href", origin);
    fireEvent.click(back);
    expect(await screen.findByRole("link", { name: "GCN-123" })).toBeInTheDocument();
    expect(screen.getByLabelText("Loại GxP")).toHaveValue(gxp);
    expect(screen.getByText("Trang 2 / 2")).toBeInTheDocument();
    expect(getCertificateReport).toHaveBeenCalledTimes(2);
  });

  it("passes applied certificate filters through metadata navigation without a new request", async () => {
    function Destination() {
      const location = useLocation();
      return <output data-testid="certificate-metadata-return">{JSON.stringify(location.state)}</output>;
    }
    render(<MemoryRouter initialEntries={["/reports?report=certificates&gxp_type=GMP&expiry_days=90&q=facility"]}>
      <Routes>
        <Route path="/reports" element={<CanonicalRecordReport access={access} kind="certificates" urlState />} />
        <Route path="/documents/certificates/:certificateId" element={<Destination />} />
      </Routes>
    </MemoryRouter>);
    fireEvent.click(await screen.findByRole("link", { name: "Xem metadata" }));
    expect(screen.getByTestId("certificate-metadata-return"))
      .toHaveTextContent("/reports?report=certificates&gxp_type=GMP&expiry_days=90&q=facility");
    expect(getCertificateReport).toHaveBeenCalledOnce();
  });


  it("restores Change Request workflow queue filters and preserves queue return through document navigation", async () => {
    function History() {
      const location = useLocation(), navigate = useNavigate();
      return <><output data-testid="queue-url">{location.pathname + location.search}</output>
        <button onClick={() => navigate(-1)}>Back</button><button onClick={() => navigate(1)}>Forward</button></>;
    }
    function Destination() {
      const location = useLocation();
      return <output data-testid="queue-document-return">{JSON.stringify(location.state)}</output>;
    }
    render(<MemoryRouter initialEntries={["/workflow?queue=change_requests&state=received&q=old"]}>
      <History /><Routes>
        <Route path="/workflow" element={<CanonicalRecordReport access={access} kind="change_requests" returnQueue="change_requests" showDocumentsLink urlState />} />
        <Route path="/documents/change-requests/:changeRequestId" element={<Destination />} />
      </Routes>
    </MemoryRouter>);
    await screen.findByRole("link", { name: "Xem tài liệu" });
    expect(screen.getByLabelText("Tìm kiếm")).toHaveValue("old");
    fireEvent.change(screen.getByLabelText("Tìm kiếm"), { target: { value: "new" } });
    fireEvent.click(screen.getByRole("button", { name: "Áp dụng bộ lọc" }));
    expect(screen.getByTestId("queue-url")).toHaveTextContent("/workflow?queue=change_requests&state=received&q=new");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByLabelText("Tìm kiếm")).toHaveValue("old");
    fireEvent.click(screen.getByRole("button", { name: "Forward" }));
    expect(screen.getByLabelText("Tìm kiếm")).toHaveValue("new");
    fireEvent.click(await screen.findByRole("link", { name: "Xem tài liệu" }));
    expect(screen.getByTestId("queue-document-return")).toHaveTextContent("/workflow?queue=change_requests&state=received&q=new");
  });

  it.each(["queue=inspection", "queue=change_requests&queue=change_requests", "queue=change_requests&state=approved", "queue=change_requests&offset=1"])("rejects invalid Change Request workflow URL before protected report fetch (%s)", query => {
    render(<MemoryRouter initialEntries={["/workflow?" + query]}>
      <CanonicalRecordReport access={access} kind="change_requests" returnQueue="change_requests" showDocumentsLink urlState />
    </MemoryRouter>);
    expect(screen.getByRole("alert")).toHaveTextContent("không hợp lệ");
    expect(getChangeRequestReport).not.toHaveBeenCalled();
  });

  it("opens Change Request checklist with the exact applied report return context", async () => {
    function Destination() {
      const location = useLocation();
      return <output data-testid="change-doc-return">{JSON.stringify(location.state)}</output>;
    }
    render(<MemoryRouter initialEntries={["/reports?report=change_requests&state=received&q=facility"]}>
      <Routes>
        <Route path="/reports" element={<CanonicalRecordReport access={access} kind="change_requests" showDocumentsLink urlState />} />
        <Route path="/documents/change-requests/:changeRequestId" element={<Destination />} />
      </Routes>
    </MemoryRouter>);
    fireEvent.click(await screen.findByRole("link", { name: "Xem tài liệu" }));
    expect(screen.getByTestId("change-doc-return")).toHaveTextContent("/reports?report=change_requests&state=received&q=facility");
    expect(getChangeRequestReport).toHaveBeenCalledOnce();
  });

  it("filters current Certificates by GxP and expiry window, linking to exact UUID", async () => {
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" /></MemoryRouter>);
    expect(await screen.findByRole("link", { name: "GCN-123" })).toHaveAttribute("href", expect.stringContaining("certificate_id=cert-uuid"));
    expect(screen.getByRole("link", { name: "Xem metadata" })).toHaveAttribute("href", "/documents/certificates/cert-uuid");
    expect(screen.getByText("1 GCN")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Loại GxP"), { target: { value: "GMP" } });
    fireEvent.change(screen.getByLabelText("GCN hết hạn trong"), { target: { value: "30" } });
    fireEvent.change(screen.getByLabelText("Số GCN"), { target: { value: "GCN-123" } });
    fireEvent.submit(screen.getByRole("button", { name: "Áp dụng bộ lọc" }).closest("form")!);
    await waitFor(() => expect(vi.mocked(getCertificateReport).mock.calls.some(([filters]) =>
      filters?.gxp_type === "GMP" && filters.expiry_days === "30" && filters.number === "GCN-123")).toBe(true));
  });

  it("can start in all-current certificate mode for document browsing without changing report defaults", async () => {
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" initialCertificateExpiryDays="" /></MemoryRouter>);
    expect(await screen.findByRole("link", { name: "Xem metadata" })).toHaveAttribute("href", "/documents/certificates/cert-uuid");
    expect(screen.getByLabelText("GCN hết hạn trong")).toHaveValue("");
    expect(getCertificateReport).toHaveBeenCalledWith(expect.objectContaining({ expiry_days: "", offset: 0, export: false }),
      expect.anything(), true, null);
  });

  it.each(["GSP", "GDP"])("filters %s certificates and preserves read-only detail/metadata links", async gxp => {
    vi.mocked(getCertificateReport).mockResolvedValue({
      items: [{ ...cert, gxp_type: gxp, result_key: `site-uuid:${gxp}:facility_wide:` }],
      total_count: 1, limit: 100, offset: 0,
    });
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" initialCertificateExpiryDays="" /></MemoryRouter>);
    await screen.findByRole("link", { name: "GCN-123" });
    fireEvent.change(screen.getByLabelText("Loại GxP"), { target: { value: gxp } });
    fireEvent.click(screen.getByRole("button", { name: "Áp dụng bộ lọc" }));
    await waitFor(() => expect(getCertificateReport).toHaveBeenCalledWith(
      expect.objectContaining({ gxp_type: gxp, expiry_days: "", export: false }),
      expect.anything(), true, null,
    ));
    expect(await screen.findByRole("link", { name: "GCN-123" }))
      .toHaveAttribute("href", "/reports/certificates/cert-uuid?site_id=site-uuid");
    expect(screen.getByRole("link", { name: "Xem metadata" }))
      .toHaveAttribute("href", "/documents/certificates/cert-uuid");
    expect(screen.getByRole("button", { name: "Xuất CSV (Excel)" })).toBeEnabled();
  });

  it("carries exact applied Certificate filters and pagination into the owning Case navigation hint", async () => {
    vi.mocked(getCertificateReport).mockResolvedValue({
      items: [{ ...cert, case_id: "case-uuid" }], total_count: 101, limit: 100, offset: 100,
    });
    function Destination() {
      const location = useLocation();
      return <output data-testid="certificate-case-origin">{JSON.stringify(location.state)}</output>;
    }
    render(<MemoryRouter initialEntries={["/reports?report=certificates&gxp_type=GMP&expiry_days=30&q=site&offset=100"]}>
      <Routes>
        <Route path="/reports" element={<CanonicalRecordReport access={access} kind="certificates" urlState />} />
        <Route path="/cases/:caseId" element={<Destination />} />
      </Routes>
    </MemoryRouter>);
    fireEvent.click(await screen.findByRole("link", { name: "Mở Case" }));
    expect(screen.getByTestId("certificate-case-origin"))
      .toHaveTextContent("/reports?report=certificates&gxp_type=GMP&expiry_days=30&q=site&offset=100");
    expect(getCertificateReport).toHaveBeenCalledOnce();
  });

  it("opens an issuing Case directly from the Certificate report using a link that CaseDirectOpen must independently verify", async () => {
    vi.mocked(getCertificateReport).mockResolvedValue({
      items: [{ ...cert, gxp_type: "GMP", case_id: "case-uuid" }],
      total_count: 1, limit: 100, offset: 0,
    });
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" /></MemoryRouter>);
    const link = await screen.findByRole("link", { name: "Mở Case" });
    const url = new URL(link.getAttribute("href")!, "https://app.test");
    expect(url.pathname).toBe("/cases/case-uuid");
    expect(url.searchParams.get("source_certificate_id")).toBe("cert-uuid");
    expect(url.searchParams.get("source_site_id")).toBe("site-uuid");
    expect(getChangeRequestReport).not.toHaveBeenCalled();
  });

  it.each(["GSP", "GDP"])("does not offer an unsupported %s Case deep link even if the report contains a Case ID", async gxp => {
    vi.mocked(getCertificateReport).mockResolvedValue({
      items: [{ ...cert, gxp_type: gxp, result_key: `site-uuid:${gxp}:facility_wide:`, case_id: "legacy-case" }],
      total_count: 1, limit: 100, offset: 0,
    });
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" /></MemoryRouter>);
    await screen.findByRole("link", { name: "GCN-123" });
    expect(screen.queryByRole("link", { name: "Mở Case" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "GCN-123" })).toHaveAttribute("href", "/reports/certificates/cert-uuid?site_id=site-uuid");
  });

  it("does not infer a Case for an unlinked legacy Certificate report projection", async () => {
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" /></MemoryRouter>);
    await screen.findByRole("link", { name: "GCN-123" });
    expect(screen.queryByRole("link", { name: "Mở Case" })).not.toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Case phát hành" })).toBeInTheDocument();
  });

  it("shows each Change Request identity without inventing a GxP classification", async () => {
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="change_requests" /></MemoryRouter>);
    expect(await screen.findByRole("link", { name: "123" })).toHaveAttribute("href", "/reports/change-requests/change-uuid");
    expect(screen.queryByLabelText("Loại GxP")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Trạng thái thay đổi"), { target: { value: "under_review" } });
    fireEvent.submit(screen.getByRole("button", { name: "Áp dụng bộ lọc" }).closest("form")!);
    await waitFor(() => expect(vi.mocked(getChangeRequestReport).mock.calls.some(([filters]) =>
      filters?.state === "under_review")).toBe(true));
  });

  it("links GSP to the canonical read-only detail instead of mapping it to GMP", async () => {
    vi.mocked(getCertificateReport).mockResolvedValue({ items: [{ ...cert, gxp_type: "GSP" }], total_count: 1, limit: 100, offset: 0 });
    render(<MemoryRouter><CanonicalRecordReport access={access} kind="certificates" /></MemoryRouter>);
    expect(await screen.findByRole("link", { name: "GCN-123" })).toHaveAttribute("href", "/reports/certificates/cert-uuid?site_id=site-uuid");
    expect(screen.getByRole("link", { name: "Xem metadata" })).toHaveAttribute("href", "/documents/certificates/cert-uuid");
  });

  it("does not fetch protected pages without a valid session", () => {
    render(<MemoryRouter><CanonicalRecordReport access={{ ...access, canLoadSecureApi: false }} kind="certificates" /></MemoryRouter>);
    expect(screen.getByText("Cần đăng nhập để xem báo cáo.")).toBeInTheDocument();
    expect(getCertificateReport).not.toHaveBeenCalled();
  });
});
