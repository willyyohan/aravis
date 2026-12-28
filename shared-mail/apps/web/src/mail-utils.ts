import type { SendRequest, ThreadDetailOut } from "@/api/generated/types.gen";

export const STATUS_LABELS = {
  new: "Nouveau",
  in_progress: "En cours",
  done: "Traité",
} as const;

export type MailStatus = keyof typeof STATUS_LABELS;

export const emailAddress = (value: string | null | undefined): string => {
  if (!value) return "";
  const match = value.match(/<([^>]+)>/u);
  return (match?.[1] ?? value).trim();
};

export const formatDate = (value: string | null | undefined): string => {
  if (!value) return "";
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "short",
    timeStyle: "short",
  }).format(new Date(value));
};

export const replyDefaults = (thread: ThreadDetailOut): SendRequest => {
  const first = thread.messages[0];
  const latest = thread.messages.at(-1);
  const subject = latest?.subject ?? thread.subject;
  const sender = emailAddress(first?.sender);
  return {
    reply_to_message_id: latest?.gmail_message_id ?? "",
    to: sender ? [sender] : (latest?.to_recipients ?? []),
    cc: [],
    subject: subject && !/^re:/iu.test(subject) ? `Re: ${subject}` : subject,
    body: "",
  };
};
