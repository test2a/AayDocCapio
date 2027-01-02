import { describe, expect, it } from "vitest";
import {
  buildGstActionQueue,
  buildItActionQueue,
  daysBetweenIso,
  gstCaseMatchesKpi,
  itCaseMatchesKpi,
  parsePortalDate,
} from "@/lib/notice-triage";
import type { EprocCase, GstProceedingCase } from "@/types";

const TODAY = "2027-01-10";

function itCase(overrides: Partial<EprocCase> = {}): EprocCase {
  return {
    id: "case-1",
    pan: "AABCP1234F",
    name: "Sample Client",
    ays: ["2025-26"],
    case_open: true,
    remanded: false,
    assessee: {
      name: "Sample Client",
      pan: "AABCP1234F",
      email: "client@example.com",
      phone: "",
      ward: "Sample Ward",
      umbrella: "",
    },
    docs: [],
    appeals: [],
    proc_name: "Assessment proceeding",
    year_label: "2025-26",
    downloaded_at: "2027-01-01T09:00:00",
    inferred_links: false,
    hearings: [],
    vc_requestable: false,
    owner: "",
    represented: false,
    limitations: [],
    doc_counts: {},
    related_ids: [],
    ...overrides,
  };
}

function gstCase(overrides: Partial<GstProceedingCase> = {}): GstProceedingCase {
  return {
    id: "gst-1",
    client_key: "client-1",
    client_name: "Sample Client",
    gstin: "27AABCP1234F1Z5",
    trade_name: "Sample Trade",
    notice_type: "DRC-01",
    title: "DRC-01 Show cause notice",
    reference: "ZD0001234567890",
    description: "",
    section: "73",
    issued: "2027-01-01",
    issued_raw: "01-Jan-2027",
    due: "2027-01-13",
    due_raw: "13-Jan-2027",
    raw_status: "Open",
    status: "Open",
    responded: false,
    is_order: false,
    amount: "1000",
    amount_value: 1000,
    doc_id: "doc-1",
    app_def_id: "",
    case_id: "CASE-1001",
    order_id: "",
    reply_id: "",
    detail_url: "",
    arn: "",
    appln_cd: "",
    case_source: "portal",
    downloaded_at: "2027-01-02T09:00:00",
    legacy_ref_id: false,
    case_open: true,
    remanded: false,
    portal_closed: false,
    chain_key: "chain-1",
    detail_kind: "notice",
    hearing_date: "",
    reply_due_date: "",
    payment_due_date: "",
    order_date: "",
    period_from: "",
    period_to: "",
    case_tpe_cd: "",
    case_type_name: "",
    has_appeal_order: false,
    has_appeal: false,
    linked_case_ref: "",
    linked_order: null,
    chains: [],
    docs: [],
    history: [],
    limitations: [],
    ...overrides,
  };
}

describe("notice triage helpers", () => {
  it("parses portal and ISO date formats", () => {
    expect(parsePortalDate("2027-01-10")).toBe("2027-01-10");
    expect(parsePortalDate("10-Jan-2027")).toBe("2027-01-10");
    expect(parsePortalDate("10 Jan 2027")).toBe("2027-01-10");
    expect(parsePortalDate("10/01/2027")).toBe("2027-01-10");
    expect(parsePortalDate("As Applicable*")).toBeNull();
    expect(parsePortalDate("")).toBeNull();
    expect(daysBetweenIso(TODAY, "2027-01-13")).toBe(3);
    expect(daysBetweenIso(TODAY, "2027-01-07")).toBe(-3);
  });

  it("matches Income Tax KPI buckets to open notices", () => {
    const dueSoon = itCase({
      docs: [
        {
          id: "doc-1",
          kind: "notice",
          title: "Notice under section 143(2)",
          section: "143(2)",
          issued: "2027-01-01",
          served: "",
          reply_deadline: "2027-01-13",
          urg: "High",
          triggered_by: "",
          remands: "",
          parent: "",
          note: "",
          files: [],
          inferred: {},
          status: "Open",
          responded: false,
          viewed_by_ao: "",
          responded_on: "",
          responses: [],
          din: "",
        },
      ],
    });
    expect(itCaseMatchesKpi(dueSoon, "due7", TODAY)).toBe(true);
    expect(itCaseMatchesKpi(dueSoon, "due15", TODAY)).toBe(true);
    expect(itCaseMatchesKpi(dueSoon, "fresh_notices", TODAY)).toBe(false);

    const fresh = itCase({
      docs: [
        {
          ...dueSoon.docs[0],
          id: "doc-2",
          reply_deadline: "",
        },
      ],
    });
    expect(itCaseMatchesKpi(fresh, "fresh_notices", TODAY)).toBe(true);

    const queue = buildItActionQueue([fresh, dueSoon], TODAY);
    expect(queue.map((item) => item.id)).toEqual(["case-1:doc-1", "case-1:doc-2"]);
    expect(queue[0].dueLabel).toBe("Due in 3d");
    expect(queue[1].dueLabel).toBe("No due date");
  });

  it("matches GST KPI buckets and sorts overdue notices first", () => {
    const dueSoon = gstCase({ id: "gst-due", due: "2027-01-13" });
    const overdue = gstCase({
      id: "gst-overdue",
      client_name: "Second Sample Client",
      due: "2027-01-07",
    });
    const order = gstCase({ id: "gst-order", is_order: true, case_open: false });

    expect(gstCaseMatchesKpi(dueSoon, "due7", TODAY)).toBe(true);
    expect(gstCaseMatchesKpi(dueSoon, "overdue", TODAY)).toBe(false);
    expect(gstCaseMatchesKpi(overdue, "overdue", TODAY)).toBe(true);
    expect(gstCaseMatchesKpi(order, "orders", TODAY)).toBe(true);
    expect(gstCaseMatchesKpi(order, "fresh_notices", TODAY)).toBe(false);

    const queue = buildGstActionQueue([dueSoon, overdue, order], TODAY);
    expect(queue.map((item) => item.id)).toEqual(["gst-overdue", "gst-due"]);
    expect(queue[0].dueLabel).toBe("Overdue by 3d");
    expect(queue[0].tone).toBe("destructive");
    expect(queue[1].dueLabel).toBe("Due in 3d");
  });
});
