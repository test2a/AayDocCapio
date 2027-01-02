import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download, Mail, Plus, Save, Send, Trash2, Upload } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import type { SettingsEmail, SettingsEmailTemplate } from "@/types";
import {
  CheckboxField,
  Feedback,
  NumberField,
  readFileText,
  useSettingsMutation,
} from "./shared";

export function EmailSection({ email }: { email: SettingsEmail }) {
  const [host, setHost] = useState(email.smtp_host);
  const [port, setPort] = useState(email.smtp_port);
  const [user, setUser] = useState(email.smtp_user);
  const [fromAddress, setFromAddress] = useState(email.smtp_from);
  const [encryption, setEncryption] = useState(email.smtp_encryption);
  const [password, setPassword] = useState("");
  const [clearPassword, setClearPassword] = useState(false);
  const [firmName, setFirmName] = useState(email.firm_name);
  const [bcc, setBcc] = useState(email.bcc_addresses);
  const [templates, setTemplates] = useState<SettingsEmailTemplate[]>(
    email.templates.map((item) => ({
      ...item,
      docs: { ...item.docs },
    })),
  );
  const [activeTemplate, setActiveTemplate] = useState(email.active_template);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [importMessage, setImportMessage] = useState<string | null>(null);
  const [testMessage, setTestMessage] = useState<string | null>(null);
  const counter = useRef(1);

  useEffect(() => {
    setHost(email.smtp_host);
    setPort(email.smtp_port);
    setUser(email.smtp_user);
    setFromAddress(email.smtp_from);
    setEncryption(email.smtp_encryption);
    setFirmName(email.firm_name);
    setBcc(email.bcc_addresses);
    setTemplates(
      email.templates.map((item) => ({
        ...item,
        docs: { ...item.docs },
      })),
    );
    setActiveTemplate(
      email.active_template || email.templates[0]?.name || "",
    );
    setSelectedIndex((index) =>
      Math.min(index, Math.max(0, email.templates.length - 1)),
    );
  }, [email]);

  const mutation = useSettingsMutation(
    (body: Parameters<typeof api.updateSettingsEmail>[0]) =>
      api.updateSettingsEmail(body),
    [queryKeys.mailOptions],
  );
  const importMutation = useSettingsMutation(
    (data: Record<string, unknown>) =>
      api.importSettingsEmail(data, {
        import_smtp: true,
        import_templates: true,
      }),
    [queryKeys.mailOptions],
  );
  const testMutation = useMutation({
    mutationFn: () =>
      api.testEmailSettings({
        smtp_host: host.trim(),
        smtp_port: port,
        smtp_user: user.trim(),
        smtp_from: fromAddress.trim(),
        smtp_encryption: encryption,
        firm_name: firmName.trim(),
        bcc_addresses: bcc.trim(),
        ...(password ? { smtp_password: password } : {}),
      }),
    onSuccess: (data) => setTestMessage(data.message),
    onError: () => setTestMessage(null),
  });

  async function importFile(file: File | null) {
    setImportError(null);
    setImportMessage(null);
    if (!file) return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(await readFileText(file));
    } catch {
      setImportError("That file is not valid JSON.");
      return;
    }
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      setImportError("That file does not contain email settings.");
      return;
    }
    importMutation.mutate(parsed as Record<string, unknown>, {
      onSuccess: (data) => {
        const summary = data.email_import;
        const parts: string[] = [];
        if (summary?.smtp_imported) parts.push("SMTP settings");
        if (summary?.templates_added) {
          parts.push(
            `${summary.templates_added} template(s) added`,
          );
        }
        if (summary?.templates_updated) {
          parts.push(
            `${summary.templates_updated} template(s) updated`,
          );
        }
        setImportMessage(
          parts.length > 0
            ? `Imported ${parts.join(", ")}.`
            : "Nothing matched in that file.",
        );
        setPassword("");
        setClearPassword(false);
      },
    });
  }

  const selected = templates[selectedIndex] ?? templates[0] ?? null;

  function updateSelected(patch: Partial<SettingsEmailTemplate>) {
    if (!selected) return;
    const oldName = selected.name;
    setTemplates((previous) =>
      previous.map((item, index) =>
        index === selectedIndex
          ? {
              ...item,
              ...patch,
              docs: patch.docs ? { ...patch.docs } : item.docs,
            }
          : item,
      ),
    );
    if (
      patch.name !== undefined &&
      activeTemplate === oldName &&
      patch.name.trim()
    ) {
      setActiveTemplate(patch.name);
    }
    setFeedback(null);
  }

  function addTemplate() {
    const existing = new Set(templates.map((item) => item.name.trim()));
    let name = "New Template";
    while (existing.has(name)) {
      counter.current += 1;
      name = `New Template ${counter.current}`;
    }
    const next: SettingsEmailTemplate = {
      name,
      subject: "",
      body: "",
      docs: {},
    };
    setTemplates((previous) => [...previous, next]);
    setSelectedIndex(templates.length);
    if (!activeTemplate) setActiveTemplate(name);
    setFeedback(null);
  }

  function removeSelected() {
    if (!selected || templates.length <= 1) return;
    const remaining = templates.filter((_item, index) => index !== selectedIndex);
    setTemplates(remaining);
    setSelectedIndex((index) =>
      Math.min(index, Math.max(0, remaining.length - 1)),
    );
    if (activeTemplate === selected.name) {
      setActiveTemplate(remaining[0]?.name ?? "");
    }
    setFeedback(null);
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Email and SMTP</h2>
        <p className="text-sm text-muted-foreground">
          Configure the outgoing mail server and the templates used by Mail
          Docs. Saved passwords are never sent back to this browser.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Mail className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">SMTP server</CardTitle>
          </div>
          <CardDescription>
            Used when sending documents to clients from Mail Docs.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="smtp-host">SMTP server</Label>
              <Input
                id="smtp-host"
                value={host}
                onChange={(event) => {
                  setHost(event.target.value);
                  setFeedback(null);
                }}
                placeholder="smtp.example.com"
                autoComplete="off"
              />
            </div>
            <NumberField
              id="smtp-port"
              label="Port"
              value={port}
              min={1}
              max={65535}
              onChange={(value) => {
                setPort(value);
                setFeedback(null);
              }}
            />
            <div className="space-y-2">
              <Label htmlFor="smtp-user">Username / email</Label>
              <Input
                id="smtp-user"
                value={user}
                onChange={(event) => {
                  setUser(event.target.value);
                  setFeedback(null);
                }}
                placeholder="firm@example.com"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="smtp-from">Send As / From address</Label>
              <Input
                id="smtp-from"
                value={fromAddress}
                onChange={(event) => {
                  setFromAddress(event.target.value);
                  setFeedback(null);
                }}
                placeholder="Optional; uses username when blank"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="smtp-password">SMTP password</Label>
              <Input
                id="smtp-password"
                type="password"
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                  setClearPassword(false);
                  setFeedback(null);
                }}
                placeholder={
                  email.has_password
                    ? "Saved password is kept when left blank"
                    : "Enter password"
                }
                autoComplete="new-password"
                disabled={clearPassword}
              />
              <p className="text-xs text-muted-foreground">
                {email.has_password
                  ? "A password is saved on the server. Leave this blank to keep it."
                  : "No password is saved yet."}
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="smtp-encryption">Encryption</Label>
              <Select
                value={encryption}
                onValueChange={(value) => {
                  setEncryption(value);
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="smtp-encryption" aria-label="Encryption">
                  <SelectValue placeholder="Choose encryption" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="STARTTLS">STARTTLS</SelectItem>
                  <SelectItem value="SSL/TLS">SSL/TLS</SelectItem>
                  <SelectItem value="None">None</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="smtp-firm-name">Firm name</Label>
              <Input
                id="smtp-firm-name"
                value={firmName}
                onChange={(event) => {
                  setFirmName(event.target.value);
                  setFeedback(null);
                }}
                placeholder="Used in the {firm_name} placeholder"
                autoComplete="organization"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="smtp-bcc">BCC addresses</Label>
              <Input
                id="smtp-bcc"
                value={bcc}
                onChange={(event) => {
                  setBcc(event.target.value);
                  setFeedback(null);
                }}
                placeholder="partner@example.com; team@example.com"
                autoComplete="off"
              />
            </div>
          </div>
          {email.has_password ? (
            <CheckboxField
              id="smtp-clear-password"
              label="Remove the saved SMTP password"
              description="The stored password is cleared when you save these settings."
              checked={clearPassword}
              onChange={(checked) => {
                setClearPassword(checked);
                if (checked) setPassword("");
                setFeedback(null);
              }}
            />
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Email templates</CardTitle>
          <CardDescription>
            Templates decide the subject, message body and which documents can
            be attached. Choose one active template and edit the others freely.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {templates.length > 0 ? (
            <>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="active-template">Active template</Label>
                  <Select
                    value={activeTemplate}
                    onValueChange={(value) => {
                      setActiveTemplate(value);
                      setFeedback(null);
                    }}
                  >
                    <SelectTrigger id="active-template" aria-label="Active template">
                      <SelectValue placeholder="Choose active template" />
                    </SelectTrigger>
                    <SelectContent>
                      {templates.map((template) => (
                        <SelectItem
                          key={template.name}
                          value={template.name}
                        >
                          {template.name || "Untitled template"}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex flex-col justify-end">
                  <p className="text-xs text-muted-foreground">
                    Select a template below to edit its content. Changes are
                    saved together with the SMTP settings.
                  </p>
                </div>
              </div>

              <div className="grid gap-4 lg:grid-cols-[220px_minmax(0,1fr)]">
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium">Templates</p>
                    <Button type="button" size="sm" variant="outline" onClick={addTemplate}>
                      <Plus aria-hidden="true" />
                      Add
                    </Button>
                  </div>
                  <div className="max-h-64 space-y-1 overflow-y-auto pr-1">
                    {templates.map((template, index) => (
                      <button
                        key={`${template.name}-${index}`}
                        type="button"
                        aria-pressed={index === selectedIndex}
                        onClick={() => setSelectedIndex(index)}
                        className={`flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-sm transition-colors ${
                          index === selectedIndex
                            ? "border-primary bg-primary/10 text-foreground"
                            : "border-border/70 bg-background/60 hover:border-primary/40"
                        }`}
                      >
                        <span className="min-w-0">
                          <span className="block truncate font-medium">
                            {template.name || "Untitled template"}
                          </span>
                          {template.subject ? (
                            <span className="block truncate text-xs text-muted-foreground">
                              {template.subject}
                            </span>
                          ) : null}
                        </span>
                        {activeTemplate === template.name ? (
                          <Badge variant="success">Active</Badge>
                        ) : null}
                      </button>
                    ))}
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={templates.length <= 1 || !selected}
                    onClick={removeSelected}
                  >
                    <Trash2 aria-hidden="true" />
                    Remove selected template
                  </Button>
                </div>

                {selected ? (
                  <div className="space-y-4 rounded-lg border border-border/70 bg-background/50 p-4">
                    <div className="space-y-2">
                      <Label htmlFor="template-name">Template name</Label>
                      <Input
                        id="template-name"
                        value={selected.name}
                        onChange={(event) =>
                          updateSelected({ name: event.target.value })
                        }
                        placeholder="e.g. Standard firm email"
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="template-subject">Subject</Label>
                      <Input
                        id="template-subject"
                        value={selected.subject}
                        onChange={(event) =>
                          updateSelected({ subject: event.target.value })
                        }
                        placeholder="Your documents for {ay}"
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="template-body">Message body</Label>
                      <Textarea
                        id="template-body"
                        value={selected.body}
                        onChange={(event) =>
                          updateSelected({ body: event.target.value })
                        }
                        placeholder="<p>Dear {client_name},</p>"
                        className="min-h-48 font-mono text-xs"
                      />
                      <p className="text-xs text-muted-foreground">
                        HTML is allowed. Placeholders such as {"{client_name}"},{" "}
                        {"{ay}"}, {"{firm_name}"} and {"{documents}"} are filled
                        when a mail is prepared.
                      </p>
                    </div>
                    <div className="space-y-2">
                      <p className="text-sm font-medium">Documents to attach</p>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {email.document_options.map((option) => (
                          <CheckboxField
                            key={option.id}
                            id={`template-doc-${option.id}`}
                            label={option.label}
                            className="p-2"
                            checked={Boolean(selected.docs?.[option.id])}
                            onChange={(checked) =>
                              updateSelected({
                                docs: {
                                  ...(selected.docs || {}),
                                  [option.id]: checked,
                                },
                              })
                            }
                          />
                        ))}
                      </div>
                    </div>
                  </div>
                ) : null}
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              No email templates are saved yet.
            </p>
          )}

          <Feedback
            error={mutation.isError ? mutation.error : undefined}
            success={feedback}
          />
          <Button
            type="button"
            disabled={mutation.isPending}
            onClick={() => {
              const body: Parameters<typeof api.updateSettingsEmail>[0] = {
                smtp_host: host.trim(),
                smtp_port: port,
                smtp_user: user.trim(),
                smtp_from: fromAddress.trim(),
                smtp_encryption: encryption,
                firm_name: firmName.trim(),
                bcc_addresses: bcc.trim(),
                templates,
                active_template: activeTemplate,
              };
              if (clearPassword) {
                body.clear_password = true;
              } else if (password) {
                body.smtp_password = password;
              }
              setFeedback(null);
              mutation.mutate(body, {
                onSuccess: () => {
                  setPassword("");
                  setClearPassword(false);
                  setFeedback("Email settings saved.");
                },
              });
            }}
          >
            <Save aria-hidden="true" />
            {mutation.isPending ? "Saving..." : "Save email settings"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Test email and transfer settings</CardTitle>
          <CardDescription>
            Send a test message with the values above, or export and import SMTP
            settings and templates as a JSON file. The SMTP password is never
            shown in the browser or returned as plain text.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={testMutation.isPending}
              onClick={() => {
                setTestMessage(null);
                testMutation.mutate();
              }}
            >
              <Send aria-hidden="true" />
              {testMutation.isPending ? "Sending..." : "Send test email"}
            </Button>
            <Button type="button" variant="outline" asChild>
              <a
                href="/api/settings/email/export?include_smtp=true&include_templates=true"
                download="AayDocCapio_EmailSettings.json"
              >
                <Download aria-hidden="true" />
                Export email settings
              </a>
            </Button>
            <Button
              type="button"
              variant="outline"
              asChild
              disabled={importMutation.isPending}
            >
              <label htmlFor="email-import-file" className="cursor-pointer">
                <Upload aria-hidden="true" />
                {importMutation.isPending ? "Importing..." : "Import email settings"}
              </label>
            </Button>
            <input
              id="email-import-file"
              type="file"
              accept=".json,application/json"
              className="sr-only"
              onChange={(event) => {
                const file = event.target.files?.[0] ?? null;
                void importFile(file);
                event.target.value = "";
              }}
            />
          </div>
          {testMutation.isSuccess ? (
            <Feedback success={testMessage} />
          ) : null}
          {testMutation.isError ? (
            <Feedback
              error={testMutation.error}
              errorTitle="Test email failed"
            />
          ) : null}
          {importMutation.isSuccess ? (
            <Feedback success={importMessage} />
          ) : null}
          {importMutation.isError ? (
            <Feedback
              error={importMutation.error}
              errorTitle="Could not import email settings"
            />
          ) : null}
          {importError ? (
            <Feedback error={new Error(importError)} errorTitle="Import failed" />
          ) : null}
          <p className="text-xs text-muted-foreground">
            Export downloads all SMTP settings and templates. Import overwrites
            templates with the same name and adds new ones.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
