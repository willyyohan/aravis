import { describe, expect, test } from "bun:test";

import type { ThreadDetailOut } from "@/api/generated/types.gen";
import { emailAddress, replyDefaults, STATUS_LABELS } from "@/mail-utils";

const thread = {
  id: "thread-id",
  owner_id: "owner-id",
  account_email: "team@example.com",
  gmail_thread_id: "gmail-thread",
  subject: "Question client",
  snippet: "Bonjour",
  status: "new",
  created_at: "2026-01-01T10:00:00Z",
  updated_at: "2026-01-01T10:00:00Z",
  messages: [
    {
      id: "message-id",
      gmail_message_id: "gmail-message",
      sender: "Alice <alice@example.com>",
      subject: "Question client",
      to_recipients: ["team@example.com"],
      cc_recipients: [],
      snippet: "Bonjour",
      plaintext_body: "Bonjour",
      attachments: [],
    },
  ],
  notes: [],
  events: [],
} satisfies ThreadDetailOut;

describe("mail utils", () => {
  test("extracts an address from a display name", () => {
    expect(emailAddress("Alice <alice@example.com>")).toBe("alice@example.com");
  });

  test("prepares a reply without sending it", () => {
    expect(replyDefaults(thread)).toEqual({
      reply_to_message_id: "gmail-message",
      to: ["alice@example.com"],
      cc: [],
      subject: "Re: Question client",
      body: "",
    });
  });

  test("labels every workflow status", () => {
    expect(STATUS_LABELS).toEqual({ new: "Nouveau", in_progress: "En cours", done: "Traité" });
  });
});
