import { CaseFieldMutationRecoveryError } from "./caseFieldMutationRecovery";
import "@testing-library/jest-dom/vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Suspense, startTransition, useState } from "react";

import type { CaseWorkspace, InspectionFolderLookup } from "../../types";
import { CaseDraftSession } from "./CaseDraftSession";
import { CaseApplicationWorkspace } from "./CaseApplicationWorkspace";

const workspace = {
  case_summary: {
    id: "case-139",
    row_version: 1,
    legacy_inspection_id: 139,
    legacy_inspection_code: "KT-139-GMP",
    site_id: "site-16",
    legacy_site_id: 16,
    facility_name: "Cơ sở kiểm tra",
    company_name: "Công ty kiểm tra",
    gxp_type: "GMP",
    scope_code: null,
    applicable_standard: null,
    inspection_type: null,
    state: "inspection_completed",
    opened_year: 2018,
  },
  application: { row_version: null, submitted_on: null, dossier_code: null, dossier_reference: null, applicant_name: null, assigned_specialist: null, assigned_specialist_source: null },
} as CaseWorkspace;

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, reject, resolve };
}

function withIdentity(overrides: Partial<CaseWorkspace["case_summary"]>): CaseWorkspace {
  return { ...workspace, case_summary: { ...workspace.case_summary, ...overrides } };
}

function resolved(relativePath: string): InspectionFolderLookup {
  return {
    status: "resolved",
    candidate_count: 1,
    relative_path: relativePath,
    source: "live_resolution",
    detail: null,
    storage_class: "synology_legacy",
  };
}

describe("CaseApplicationWorkspace inspection-folder lookup", () => {
  it("surfaces AMBIGUOUS without auto-selecting a folder", async () => {
    const onResolveInspectionFolder = vi.fn().mockResolvedValue({
      status: "ambiguous",
      candidate_count: 2,
      relative_path: null,
    });
    render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("không chọn tự động");
    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
    expect(screen.queryByText("Đã tìm thấy thư mục:")).not.toBeInTheDocument();
  });

  it("surfaces NOT_FOUND without fallback", async () => {
    render(
      <CaseApplicationWorkspace
        caseWorkspace={workspace}
        onResolveInspectionFolder={vi.fn().mockResolvedValue({ status: "not_found", candidate_count: 0, relative_path: null })}
        onSave={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy thư mục kiểm tra khớp chính xác");
  });

  it("renders a resolved relative path", async () => {
    render(
      <CaseApplicationWorkspace
        caseWorkspace={workspace}
        onResolveInspectionFolder={vi.fn().mockResolvedValue({
          status: "resolved",
          candidate_count: 1,
          relative_path: "2024/Facility - (ID-16) - (KT-139-GMP)",
        })}
        onSave={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    expect(await screen.findByText("Đã tìm thấy thư mục: 2024/Facility - (ID-16) - (KT-139-GMP)")).toBeInTheDocument();
  });

  it("surfaces INVALID as an anchor state rather than a storage failure", async () => {
    render(
      <CaseApplicationWorkspace
        caseWorkspace={workspace}
        onResolveInspectionFolder={vi.fn().mockResolvedValue({ status: "invalid", candidate_count: 0, relative_path: null })}
        onSave={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Chưa đủ thông tin để tìm thư mục kiểm tra");
    expect(screen.queryByText("Không thể truy cập lưu trữ:")).not.toBeInTheDocument();
  });

  it("prevents duplicate submissions while the lookup is pending", async () => {
    let resolveLookup: (value: {
      status: "resolved";
      candidate_count: number;
      relative_path: string;
      source: string;
      detail: string | null;
      storage_class: string;
    }) => void;
    const onResolveInspectionFolder = vi.fn(
      () => new Promise<{
        status: "resolved";
        candidate_count: number;
        relative_path: string;
        source: string;
        detail: string | null;
        storage_class: string;
      }>((resolve) => {
        resolveLookup = resolve;
      }),
    );
    render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    const button = screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" });
    fireEvent.click(button);
    fireEvent.click(button);

    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
    expect(button).toBeDisabled();
    await act(async () => {
      resolveLookup!({
        status: "resolved",
        candidate_count: 1,
        relative_path: "2024/folder",
        source: "live_resolution",
        detail: null,
        storage_class: "synology_legacy",
      });
    });
  });

  it("keeps infrastructure failures distinct from semantic lookup states", async () => {
    render(
      <CaseApplicationWorkspace
        caseWorkspace={workspace}
        onResolveInspectionFolder={vi.fn().mockRejectedValue(new Error("SMB unavailable"))}
        onSave={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Không thể truy cập lưu trữ: SMB unavailable");
    expect(screen.queryByText(/Chưa đủ thông tin để tìm thư mục kiểm tra/)).not.toBeInTheDocument();
  });

  it("rejects a late success from case A after switching to case B and releases B lookup", async () => {
    const pendingA = deferred<InspectionFolderLookup>();
    const onResolveInspectionFolder = vi.fn().mockReturnValueOnce(pendingA.promise).mockResolvedValueOnce(resolved("2025/B"));
    const onSave = vi.fn();
    const view = render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={onSave} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace caseWorkspace={withIdentity({ id: "case-B", site_id: "site-B", legacy_site_id: 17, legacy_inspection_code: "KT-B-GMP" })} onResolveInspectionFolder={onResolveInspectionFolder} onSave={onSave} />);

    const buttonB = screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" });
    expect(buttonB).toBeEnabled();
    await act(async () => pendingA.resolve(resolved("2024/A")));
    expect(screen.queryByText("Đã tìm thấy thư mục: 2024/A")).not.toBeInTheDocument();

    fireEvent.click(buttonB);
    expect(await screen.findByText("Đã tìm thấy thư mục: 2025/B")).toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledTimes(2);
    expect(onSave).not.toHaveBeenCalled();
  });

  it("rejects a late infrastructure error from case A after switching to case B", async () => {
    const pendingA = deferred<InspectionFolderLookup>();
    const onResolveInspectionFolder = vi.fn().mockReturnValue(pendingA.promise);
    const view = render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace caseWorkspace={withIdentity({ id: "case-B", site_id: "site-B", legacy_site_id: 17, legacy_inspection_code: "KT-B-GMP" })} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" })).toBeEnabled();

    await act(async () => pendingA.reject(new Error("A storage unavailable")));
    expect(screen.queryByText(/A storage unavailable/)).not.toBeInTheDocument();
  });

  it("owns A → B → A responses by operation generation rather than case ID alone", async () => {
    const firstA = deferred<InspectionFolderLookup>();
    const pendingB = deferred<InspectionFolderLookup>();
    const secondA = deferred<InspectionFolderLookup>();
    const onResolveInspectionFolder = vi.fn()
      .mockReturnValueOnce(firstA.promise)
      .mockReturnValueOnce(pendingB.promise)
      .mockReturnValueOnce(secondA.promise);
    const view = render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace caseWorkspace={withIdentity({ id: "case-B", site_id: "site-B", legacy_site_id: 17, legacy_inspection_code: "KT-B-GMP" })} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace caseWorkspace={{ ...workspace, case_summary: { ...workspace.case_summary } }} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    await act(async () => secondA.resolve(resolved("2026/A-generation-2")));
    expect(screen.getByText("Đã tìm thấy thư mục: 2026/A-generation-2")).toBeInTheDocument();
    await act(async () => pendingB.resolve(resolved("2025/B")));
    await act(async () => firstA.resolve(resolved("2024/A-generation-1")));
    expect(screen.getByText("Đã tìm thấy thư mục: 2026/A-generation-2")).toBeInTheDocument();
    expect(screen.queryByText(/2025\/B|2024\/A-generation-1/)).not.toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledTimes(3);
  });

  it("preserves an owned result across a same-identity workspace refresh without another request", async () => {
    const onResolveInspectionFolder = vi.fn().mockResolvedValue(resolved("2024/A"));
    const view = render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    expect(await screen.findByText("Đã tìm thấy thư mục: 2024/A")).toBeInTheDocument();

    view.rerender(<CaseApplicationWorkspace caseWorkspace={{ ...workspace, application: { ...workspace.application, dossier_code: "REFRESHED" } }} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    expect(screen.getByText("Đã tìm thấy thư mục: 2024/A")).toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
  });

  it.each([
    ["case UUID", { id: "case-B" }],
    ["site UUID", { site_id: "site-B" }],
    ["legacy site ID", { legacy_site_id: 17 }],
    ["inspection code", { legacy_inspection_code: "KT-B-GMP" }],
  ])("clears an owned result when %s changes", async (_label, identityChange) => {
    const onResolveInspectionFolder = vi.fn().mockResolvedValue(resolved("2024/A"));
    const view = render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    expect(await screen.findByText("Đã tìm thấy thư mục: 2024/A")).toBeInTheDocument();

    view.rerender(<CaseApplicationWorkspace caseWorkspace={withIdentity(identityChange)} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    expect(screen.queryByText("Đã tìm thấy thư mục: 2024/A")).not.toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
  });

  it("does not resolve a folder from focus-only keyboard navigation", () => {
    const onResolveInspectionFolder = vi.fn();
    render(<CaseApplicationWorkspace caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" });
    fireEvent.focus(button);
    fireEvent.keyDown(button, { key: "Tab" });
    expect(onResolveInspectionFolder).not.toHaveBeenCalled();
  });

  it("rejects a late result when the same Case moves to another authenticated access generation", async () => {
    const pendingA = deferred<InspectionFolderLookup>();
    const onResolveInspectionFolder = vi.fn().mockReturnValueOnce(pendingA.promise).mockResolvedValueOnce(resolved("session-B"));
    const view = render(<CaseApplicationWorkspace accessGeneration={1} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace accessGeneration={2} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" })).toBeEnabled();
    await act(async () => pendingA.resolve(resolved("session-A")));
    expect(screen.queryByText("Đã tìm thấy thư mục: session-A")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    expect(await screen.findByText("Đã tìm thấy thư mục: session-B")).toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledTimes(2);
  });

  it("fails closed when access is removed while lookup is pending", async () => {
    const pendingA = deferred<InspectionFolderLookup>();
    const onResolveInspectionFolder = vi.fn().mockReturnValue(pendingA.promise);
    const view = render(<CaseApplicationWorkspace accessGeneration={1} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    view.rerender(<CaseApplicationWorkspace accessGeneration={null} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" })).toBeDisabled();
    await act(async () => pendingA.reject(Object.assign(new Error("expired session"), { status: 401 })));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
  });

  it("owns A → B → A access responses by generation", async () => {
    const firstA = deferred<InspectionFolderLookup>();
    const pendingB = deferred<InspectionFolderLookup>();
    const secondA = deferred<InspectionFolderLookup>();
    const onResolveInspectionFolder = vi.fn()
      .mockReturnValueOnce(firstA.promise)
      .mockReturnValueOnce(pendingB.promise)
      .mockReturnValueOnce(secondA.promise);
    const view = render(<CaseApplicationWorkspace accessGeneration={1} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace accessGeneration={2} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    view.rerender(<CaseApplicationWorkspace accessGeneration={3} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    await act(async () => secondA.resolve(resolved("session-A-generation-2")));
    await act(async () => pendingB.reject(Object.assign(new Error("old role denied"), { status: 403 })));
    await act(async () => firstA.resolve(resolved("session-A-generation-1")));
    expect(screen.getByText("Đã tìm thấy thư mục: session-A-generation-2")).toBeInTheDocument();
    expect(screen.queryByText(/session-A-generation-1|old role denied/)).not.toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledTimes(3);
  });

  it("preserves an owned result for harmless rerenders in the same access generation", async () => {
    const onResolveInspectionFolder = vi.fn().mockResolvedValue(resolved("same-session"));
    const view = render(<CaseApplicationWorkspace accessGeneration={4} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));
    expect(await screen.findByText("Đã tìm thấy thư mục: same-session")).toBeInTheDocument();

    view.rerender(<CaseApplicationWorkspace accessGeneration={4} caseWorkspace={{ ...workspace, application: { ...workspace.application } }} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);
    expect(screen.getByText("Đã tìm thấy thư mục: same-session")).toBeInTheDocument();
    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
  });

  it.each([401, 403])("shows a current access failure once without retrying: %s", async (status) => {
    const onResolveInspectionFolder = vi.fn().mockRejectedValue(Object.assign(new Error(`access denied ${status}`), { status }));
    render(<CaseApplicationWorkspace accessGeneration={7} caseWorkspace={workspace} onResolveInspectionFolder={onResolveInspectionFolder} onSave={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(`access denied ${status}`);
    expect(onResolveInspectionFolder).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "Tra cứu thư mục kiểm tra" })).toBeEnabled();
  });
});


describe("Case-scoped application draft lifetime", () => {
  const canonical = (version = 4) => ({ ...workspace, application: { ...workspace.application, row_version: version, dossier_code: "Canonical" } });
  it("pins the original token through remount/refresh/409 and Cancel starts a new edit generation", async () => {
    const onSave = vi.fn().mockRejectedValue(Object.assign(new Error("Conflict"), { status: 409 }));
    const renderEditor = (show: boolean, version = 4) => <CaseDraftSession identity="access-1:case-A">{show ? <CaseApplicationWorkspace caseWorkspace={canonical(version)} onSave={onSave} onResolveInspectionFolder={vi.fn()} /> : null}</CaseDraftSession>;
    const view = render(renderEditor(true));
    fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
    fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Original intent" } });
    view.rerender(renderEditor(false));view.rerender(renderEditor(true, 9));
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Original intent");
    fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));
    await screen.findByRole("alert");
    expect(onSave).toHaveBeenCalledWith({ expected_version: 4, dossier_code: "Original intent" });
    view.rerender(renderEditor(false));view.rerender(renderEditor(true, 9));
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Original intent");
    fireEvent.keyDown(screen.getByLabelText("Mã hồ sơ"), { key: "Escape" });
    view.rerender(renderEditor(false));view.rerender(renderEditor(true, 9));
    fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Canonical");
    fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));await screen.findByRole("alert");
    expect(onSave.mock.calls[1][0].expected_version).toBe(9);
  });
  it.each(["case-B", "access-2", "line-B"])("discards A at %s boundary and ignores its late completion", async next => {
    const pending = deferred<void>();
    const onSave = vi.fn().mockReturnValue(pending.promise);
    const editor = (identity: string, show = true) => <CaseDraftSession identity={identity}>{show ? <CaseApplicationWorkspace caseWorkspace={canonical()} onSave={onSave} onResolveInspectionFolder={vi.fn()} /> : null}</CaseDraftSession>;
    const view = render(editor("A"));
    fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
    fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Old A" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));
    view.rerender(editor("A", false));view.rerender(editor("A"));
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveAttribute("readonly");
    view.rerender(editor(next));view.rerender(editor("A"));
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Old A");
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveAttribute("readonly");
    expect(screen.getByRole("button", { name: "Hủy sửa Mã hồ sơ" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Not allowed" } });
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Old A");
    await act(async () => pending.resolve());
    expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Old A");
    expect(screen.getByLabelText("Mã hồ sơ")).not.toHaveAttribute("readonly");
    expect(onSave).toHaveBeenCalledOnce();
  });
});


it("keeps the committed draft writable while a new owner render is suspended and has not committed", async () => {
  const never = new Promise<void>(() => {});
  function Suspend(): null { throw never; }
  function Harness() {
    const [identity, setIdentity] = useState("A");
    return <><button onClick={() => startTransition(() => setIdentity("B"))}>Begin suspended navigation</button><Suspense fallback={<p>Loading next owner</p>}><CaseDraftSession identity={identity}><CaseApplicationWorkspace caseWorkspace={workspace} onSave={vi.fn()} onResolveInspectionFolder={vi.fn()} />{identity === "B" ? <Suspend /> : null}</CaseDraftSession></Suspense></>;
  }
  render(<Harness />);
  fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
  fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Committed A" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Begin suspended navigation" })); });
  expect(screen.queryByText("Loading next owner")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Still editing A" } });
  expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Still editing A");
});


it("retains an unresolved application command lock after Case A → B → A", async () => {
  const onSave = vi.fn().mockRejectedValue(new CaseFieldMutationRecoveryError("readback unavailable"));
  const editor = (identity: string) => <CaseDraftSession identity={identity}><CaseApplicationWorkspace caseWorkspace={{ ...workspace, application: { ...workspace.application, row_version: 4 } }} onSave={onSave} onResolveInspectionFolder={vi.fn()} /></CaseDraftSession>;
  const view = render(editor("A"));
  fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
  fireEvent.change(screen.getByLabelText("Mã hồ sơ"), { target: { value: "Original" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu Mã hồ sơ" }));
  await screen.findByText(/Chưa xác minh kết quả lưu/);
  view.rerender(editor("B"));
  view.rerender(editor("A"));
  expect(screen.getByLabelText("Mã hồ sơ")).toHaveValue("Original");
  expect(screen.getByLabelText("Mã hồ sơ")).toHaveAttribute("readonly");
  expect(screen.getByRole("button", { name: "Hủy sửa Mã hồ sơ" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Lưu Mã hồ sơ" })).toBeDisabled();
  expect(screen.getByText(/Chưa xác minh kết quả lưu/)).toBeInTheDocument();
  expect(onSave).toHaveBeenCalledOnce();
});


it.each([
  ["dossier_code", "Mã hồ sơ", "  HS-CHUAN  ", "HS-CHUAN"],
  ["applicant_name", "Người nộp hồ sơ", "  Nguyễn Văn B  ", "Nguyễn Văn B"],
  ["submitted_on", "Ngày nộp", "2026-11-10", "2026-11-10T00:00:00Z"],
] as const)("retains exact %s intent and original version after late unknown outcome A → B → A", async (field, label, typed, payload) => {
  const pending = deferred<void>();
  const onSave = vi.fn().mockReturnValue(pending.promise);
  const canon = { ...workspace, application: { ...workspace.application, row_version: 17 } };
  const editor = (identity: string) => <CaseDraftSession identity={identity}>
    <CaseApplicationWorkspace caseWorkspace={canon} onSave={onSave} onResolveInspectionFolder={vi.fn()} />
  </CaseDraftSession>;
  const view = render(editor("case-A"));
  fireEvent.doubleClick(screen.getByRole("button", { name: `Sửa ${label}` }));
  fireEvent.change(screen.getByLabelText(label), { target: { value: typed } });
  fireEvent.click(screen.getByRole("button", { name: `Lưu ${label}` }));
  expect(onSave).toHaveBeenCalledExactlyOnceWith({ expected_version: 17, [field]: payload });
  view.rerender(editor("case-B"));
  expect(screen.queryByDisplayValue(typed)).not.toBeInTheDocument();
  view.rerender(editor("case-A"));
  expect(screen.getByLabelText(label)).toHaveValue(typed);
  expect(screen.getByLabelText(label)).toHaveAttribute("readonly");
  expect(screen.getByRole("button", { name: `Hủy sửa ${label}` })).toBeDisabled();
  fireEvent.keyDown(screen.getByLabelText(label), { key: "Escape" });
  fireEvent.change(screen.getByLabelText(label), { target: { value: "tampered" } });
  expect(screen.getByLabelText(label)).toHaveValue(typed);
  await act(async () => pending.reject(new CaseFieldMutationRecoveryError("readback failed after POST")));
  expect(screen.getByLabelText(label)).toHaveValue(typed);
  expect(screen.getByLabelText(label)).toHaveAttribute("readonly");
  expect(screen.getByRole("button", { name: `Lưu ${label}` })).toBeDisabled();
  expect(onSave).toHaveBeenCalledOnce();
});

it("synchronously serializes an application save and isolates other Cases", async () => {
  const request = deferred<void>();
  const onSave = vi.fn().mockReturnValue(request.promise);
  const editor = (identity: string) => <CaseDraftSession identity={identity}><CaseApplicationWorkspace caseWorkspace={workspace} onSave={onSave} onResolveInspectionFolder={vi.fn()} /></CaseDraftSession>;
  const view = render(editor("A"));
  fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
  const save = screen.getByRole("button", { name: "Lưu Mã hồ sơ" });
  act(() => { save.click(); save.click(); });
  expect(onSave).toHaveBeenCalledOnce();
  view.rerender(editor("B"));
  fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Mã hồ sơ" }));
  expect(screen.getByRole("button", { name: "Lưu Mã hồ sơ" })).toBeEnabled();
  view.rerender(editor("A"));
  expect(screen.getByRole("button", { name: "Lưu Mã hồ sơ" })).toBeDisabled();
  await act(async () => request.resolve());
});

it("edits the canonical applicant name with the pinned application version but never writes dossier_reference", async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const canonical = { ...workspace, application: { ...workspace.application, row_version: 7, applicant_name: "Người nộp A", dossier_reference: "LEGACY-READ-ONLY" } };
  render(<CaseDraftSession identity="case-A"><CaseApplicationWorkspace caseWorkspace={canonical} onSave={onSave} onResolveInspectionFolder={vi.fn()} /></CaseDraftSession>);
  expect(screen.getByRole("button", { name: "Sửa Người nộp hồ sơ" })).toBeInTheDocument();
  fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Người nộp hồ sơ" }));
  fireEvent.change(screen.getByLabelText("Người nộp hồ sơ"), { target: { value: "  Người nộp B  " } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu Người nộp hồ sơ" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith({ expected_version: 7, applicant_name: "Người nộp B" }));
  expect(JSON.stringify(onSave.mock.calls)).not.toContain("dossier_reference");
});

it("keeps the applicant field draft and original version after a 409 conflict", async () => {
  const onSave = vi.fn().mockRejectedValue(Object.assign(new Error("conflict"), { status: 409 }));
  const canonical = { ...workspace, application: { ...workspace.application, row_version: 3, applicant_name: "Source" } };
  const view = (show: boolean, version: number) => <CaseDraftSession identity="case-A">{show ? <CaseApplicationWorkspace caseWorkspace={{ ...canonical, application: { ...canonical.application, row_version: version } }} onSave={onSave} onResolveInspectionFolder={vi.fn()} /> : null}</CaseDraftSession>;
  const rendered = render(view(true, 3));
  fireEvent.doubleClick(screen.getByRole("button", { name: "Sửa Người nộp hồ sơ" }));
  fireEvent.change(screen.getByLabelText("Người nộp hồ sơ"), { target: { value: "Retained applicant" } });
  rendered.rerender(view(false, 3));
  rendered.rerender(view(true, 9));
  expect(screen.getByLabelText("Người nộp hồ sơ")).toHaveValue("Retained applicant");
  fireEvent.click(screen.getByRole("button", { name: "Lưu Người nộp hồ sơ" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith({ expected_version: 3, applicant_name: "Retained applicant" }));
  expect(screen.getByLabelText("Người nộp hồ sơ")).toHaveValue("Retained applicant");
});
