import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useDeferredValue, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";

import { call } from "@/api/call";
import {
  addMailNote,
  getMailThread,
  getMe,
  listMailMembers,
  listMailThreads,
  sendMailReply,
  syncGmailThreads,
  updateMailThread,
} from "@/api/generated/sdk.gen";
import type { SendRequest, ThreadDetailOut } from "@/api/generated/types.gen";
import { formatDate, replyDefaults, STATUS_LABELS } from "@/mail-utils";
import type { MailStatus } from "@/mail-utils";

const EVENT_LABELS: Record<string, string> = {
  thread_updated: "Suivi mis à jour",
  note_added: "Note ajoutée",
  email_sent: "E-mail envoyé",
};

const errorMessage = (error: unknown): string =>
  error instanceof Error ? error.message : "Une erreur inattendue est survenue";

const ReplyForm = ({ thread }: { thread: ThreadDetailOut }) => {
  const queryClient = useQueryClient();
  const [reply, setReply] = useState<SendRequest>(() => replyDefaults(thread));
  const [preview, setPreview] = useState(false);
  const sendMutation = useMutation({
    mutationFn: (request: SendRequest) =>
      call(
        sendMailReply({
          path: { thread_id: thread.id },
          body: request,
          throwOnError: true,
        })
      ),
    onSuccess: async () => {
      setPreview(false);
      setReply((current) => ({ ...current, body: "" }));
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["thread", thread.id] }),
        queryClient.invalidateQueries({ queryKey: ["threads"] }),
      ]);
    },
  });

  function update<K extends keyof SendRequest>(key: K, value: SendRequest[K]) {
    setReply((current) => ({ ...current, [key]: value }));
    setPreview(false);
  }

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!preview) {
      setPreview(true);
      return;
    }
    sendMutation.mutate(reply);
  };

  return (
    <form onSubmit={submit} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
      <h3 className="font-semibold">Répondre</h3>
      <label className="block text-sm">
        <span className="mb-1 block text-slate-600">Message auquel répondre</span>
        <select
          className="w-full rounded border border-slate-300 p-2"
          value={reply.reply_to_message_id}
          onChange={(event) => update("reply_to_message_id", event.target.value)}
        >
          {thread.messages.map((message) => (
            <option key={message.id} value={message.gmail_message_id}>
              {message.sender ?? "Expéditeur inconnu"} — {formatDate(message.message_date)}
            </option>
          ))}
        </select>
      </label>
      <label className="block text-sm">
        <span className="mb-1 block text-slate-600">À</span>
        <input
          className="w-full rounded border border-slate-300 p-2"
          value={reply.to.join(", ")}
          onChange={(event) =>
            update(
              "to",
              event.target.value.split(/[,;]/u).map((value) => value.trim()).filter(Boolean)
            )
          }
          required
        />
      </label>
      <label className="block text-sm">
        <span className="mb-1 block text-slate-600">Cc</span>
        <input
          className="w-full rounded border border-slate-300 p-2"
          value={reply.cc?.join(", ") ?? ""}
          onChange={(event) =>
            update(
              "cc",
              event.target.value.split(/[,;]/u).map((value) => value.trim()).filter(Boolean)
            )
          }
        />
      </label>
      <label className="block text-sm">
        <span className="mb-1 block text-slate-600">Objet</span>
        <input
          className="w-full rounded border border-slate-300 p-2"
          value={reply.subject}
          onChange={(event) => update("subject", event.target.value)}
          required
        />
      </label>
      <label className="block text-sm">
        <span className="mb-1 block text-slate-600">Message</span>
        <textarea
          className="min-h-32 w-full rounded border border-slate-300 p-2"
          value={reply.body}
          onChange={(event) => update("body", event.target.value)}
          required
        />
      </label>
      {preview && (
        <div className="space-y-2 rounded bg-amber-50 p-3 text-sm">
          <p className="font-semibold">Vérifiez avant l’envoi définitif</p>
          <p><span className="font-medium">À :</span> {reply.to.join(", ")}</p>
          {reply.cc && reply.cc.length > 0 && <p><span className="font-medium">Cc :</span> {reply.cc.join(", ")}</p>}
          <p><span className="font-medium">Objet :</span> {reply.subject}</p>
          <p className="whitespace-pre-wrap"><span className="font-medium">Message :</span> {reply.body}</p>
        </div>
      )}
      {sendMutation.isError && <p className="text-sm text-red-700">{errorMessage(sendMutation.error)}</p>}
      {sendMutation.isSuccess && (
        <p className="text-sm text-green-700">E-mail envoyé ({sendMutation.data.gmail_message_id}).</p>
      )}
      <div className="flex gap-2">
        <button
          type="submit"
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          disabled={sendMutation.isPending || thread.messages.length === 0}
        >
          {sendMutation.isPending ? "Envoi…" : preview ? "Confirmer l’envoi" : "Relire la réponse"}
        </button>
        {preview && (
          <button type="button" className="rounded border border-slate-300 px-4 py-2 text-sm" onClick={() => setPreview(false)}>
            Modifier
          </button>
        )}
      </div>
    </form>
  );
};

const Home = () => {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const [status, setStatus] = useState<"all" | MailStatus>("all");
  const [assigned, setAssigned] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [notice, setNotice] = useState("");

  const meQuery = useQuery(queryOptions({ queryKey: ["me"], queryFn: () => call(getMe({ throwOnError: true })) }));
  const membersQuery = useQuery(
    queryOptions({ queryKey: ["members"], queryFn: () => call(listMailMembers({ throwOnError: true })) })
  );
  const threadsQuery = useQuery(
    queryOptions({
      queryKey: ["threads", deferredSearch, status, assigned],
      queryFn: () =>
        call(
          listMailThreads({
            query: {
              q: deferredSearch || null,
              status: status === "all" ? null : status,
              assigned_to: assigned || null,
              limit: 50,
              offset: 0,
            },
            throwOnError: true,
          })
        ),
    })
  );
  const threads = useMemo(() => threadsQuery.data?.items ?? [], [threadsQuery.data]);
  const members = useMemo(() => membersQuery.data ?? [], [membersQuery.data]);

  useEffect(() => {
    if (threads.length === 0) {
      setSelectedId(null);
      return;
    }
    const first = threads[0];
    if (first && (!selectedId || !threads.some((thread) => thread.id === selectedId))) {
      setSelectedId(first.id);
    }
  }, [threads, selectedId]);

  const detailQuery = useQuery(
    queryOptions({
      queryKey: ["thread", selectedId],
      enabled: selectedId !== null,
      queryFn: () => {
        if (!selectedId) throw new Error("Aucun fil sélectionné");
        return call(getMailThread({ path: { thread_id: selectedId }, throwOnError: true }));
      },
    })
  );
  const detail = detailQuery.data;

  const syncMutation = useMutation({
    mutationFn: () =>
      call(syncGmailThreads({ body: { query: "in:inbox", max_threads: 50 }, throwOnError: true })),
    onSuccess: async (result) => {
      setNotice(`${result.threads} fils et ${result.messages} messages synchronisés.`);
      await queryClient.invalidateQueries({ queryKey: ["threads"] });
    },
  });
  const updateMutation = useMutation({
    mutationFn: (changes: { status?: MailStatus; assigned_to?: string | null }) => {
      if (!selectedId) throw new Error("Aucun fil sélectionné");
      return call(
        updateMailThread({
          path: { thread_id: selectedId },
          body: changes,
          throwOnError: true,
        })
      );
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["threads"] }),
        queryClient.invalidateQueries({ queryKey: ["thread", selectedId] }),
      ]);
    },
  });
  const noteMutation = useMutation({
    mutationFn: (body: string) => {
      if (!selectedId) throw new Error("Aucun fil sélectionné");
      return call(addMailNote({ path: { thread_id: selectedId }, body: { body }, throwOnError: true }));
    },
    onSuccess: async () => {
      setNote("");
      await queryClient.invalidateQueries({ queryKey: ["thread", selectedId] });
    },
  });

  const submitNote = (event: FormEvent) => {
    event.preventDefault();
    if (note.trim()) noteMutation.mutate(note.trim());
  };

  return (
    <main className="min-h-full bg-slate-100 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 p-4">
          <div>
            <h1 className="text-2xl font-bold">Boîte mail partagée</h1>
            <p className="text-sm text-slate-600">{meQuery.data?.email ?? "Connexion…"}</p>
          </div>
          <button
            type="button"
            className="rounded bg-blue-700 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
            onClick={() => {
              setNotice("");
              syncMutation.mutate();
            }}
            disabled={syncMutation.isPending}
          >
            {syncMutation.isPending ? "Synchronisation…" : "Synchroniser Gmail"}
          </button>
        </div>
      </header>

      <div className="mx-auto max-w-7xl space-y-3 p-4">
        {(meQuery.isError || membersQuery.isError || threadsQuery.isError) && (
          <p className="rounded bg-red-50 p-3 text-sm text-red-700">
            {errorMessage(meQuery.error ?? membersQuery.error ?? threadsQuery.error)}
          </p>
        )}
        {syncMutation.isError && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{errorMessage(syncMutation.error)}</p>}
        {notice && <p className="rounded bg-green-50 p-3 text-sm text-green-700">{notice}</p>}

        <section className="grid gap-4 lg:grid-cols-[380px_1fr]">
          <div className="space-y-3">
            <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
              <input
                className="w-full rounded border border-slate-300 p-2 text-sm"
                placeholder="Rechercher un objet, un extrait ou un expéditeur"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
              <div className="grid grid-cols-2 gap-2">
                <select
                  className="rounded border border-slate-300 p-2 text-sm"
                  value={status}
                  onChange={(event) => setStatus(event.target.value as "all" | MailStatus)}
                >
                  <option value="all">Tous les statuts</option>
                  {Object.entries(STATUS_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
                <select
                  className="rounded border border-slate-300 p-2 text-sm"
                  value={assigned}
                  onChange={(event) => setAssigned(event.target.value)}
                >
                  <option value="">Tous les membres</option>
                  {members.map((member) => (
                    <option key={member.id} value={member.email ?? ""}>{member.display_name}</option>
                  ))}
                </select>
              </div>
            </div>

            <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
              <p className="border-b border-slate-200 p-3 text-sm text-slate-600">
                {threadsQuery.data?.total ?? 0} fil(s)
              </p>
              {threadsQuery.isPending && <p className="p-4 text-sm">Chargement…</p>}
              {!threadsQuery.isPending && threads.length === 0 && (
                <p className="p-4 text-sm text-slate-600">Aucun fil. Lancez une synchronisation Gmail.</p>
              )}
              <ul className="divide-y divide-slate-200">
                {threads.map((thread) => (
                  <li key={thread.id}>
                    <button
                      type="button"
                      className={`w-full p-3 text-left ${selectedId === thread.id ? "bg-blue-50" : "hover:bg-slate-50"}`}
                      onClick={() => setSelectedId(thread.id)}
                    >
                      <span className="flex items-start justify-between gap-2">
                        <span className="font-medium">{thread.subject || "(sans objet)"}</span>
                        <span className="shrink-0 rounded bg-slate-100 px-2 py-1 text-xs">
                          {STATUS_LABELS[thread.status]}
                        </span>
                      </span>
                      <span className="mt-1 block text-sm text-slate-600">{thread.snippet}</span>
                      <span className="mt-1 block text-xs text-slate-500">
                        {thread.assigned_to ?? "Non assigné"} · {formatDate(thread.last_message_at)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="space-y-4">
            {detailQuery.isPending && selectedId && <p className="rounded bg-white p-4 text-sm">Chargement du fil…</p>}
            {detailQuery.isError && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{errorMessage(detailQuery.error)}</p>}
            {detail && (
              <>
                <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-xl font-semibold">{detail.subject || "(sans objet)"}</h2>
                      <p className="text-sm text-slate-600">{detail.account_email}</p>
                    </div>
                    <div className="flex gap-2">
                      <select
                        className="rounded border border-slate-300 p-2 text-sm"
                        value={detail.status}
                        onChange={(event) => updateMutation.mutate({ status: event.target.value as MailStatus })}
                      >
                        {Object.entries(STATUS_LABELS).map(([value, label]) => (
                          <option key={value} value={value}>{label}</option>
                        ))}
                      </select>
                      <select
                        className="rounded border border-slate-300 p-2 text-sm"
                        value={detail.assigned_to ?? ""}
                        onChange={(event) => updateMutation.mutate({ assigned_to: event.target.value || null })}
                      >
                        <option value="">Non assigné</option>
                        {detail.assigned_to && !members.some((member) => member.email === detail.assigned_to) && (
                          <option value={detail.assigned_to}>{detail.assigned_to}</option>
                        )}
                        {members.map((member) => (
                          <option key={member.id} value={member.email ?? ""}>{member.display_name}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                  {updateMutation.isError && <p className="text-sm text-red-700">{errorMessage(updateMutation.error)}</p>}
                </section>

                <section className="space-y-3">
                  {detail.messages.map((message) => (
                    <article key={message.id} className="rounded-lg border border-slate-200 bg-white p-4">
                      <div className="flex flex-wrap justify-between gap-2 text-sm">
                        <p className="font-medium">{message.sender ?? "Expéditeur inconnu"}</p>
                        <p className="text-slate-500">{formatDate(message.message_date)}</p>
                      </div>
                      <p className="mt-1 text-sm text-slate-600">À : {message.to_recipients.join(", ")}</p>
                      <p className="mt-3 whitespace-pre-wrap text-sm">{message.plaintext_body || message.snippet}</p>
                      {message.attachments.length > 0 && (
                        <p className="mt-2 text-xs text-slate-500">{message.attachments.length} pièce(s) jointe(s), métadonnées uniquement</p>
                      )}
                    </article>
                  ))}
                </section>

                <ReplyForm key={detail.id} thread={detail} />

                <section className="rounded-lg border border-slate-200 bg-white p-4">
                  <h3 className="font-semibold">Notes internes</h3>
                  <ul className="mt-2 space-y-2">
                    {detail.notes.map((item) => (
                      <li key={item.id} className="rounded bg-yellow-50 p-3 text-sm">
                        <p className="whitespace-pre-wrap">{item.body}</p>
                        <p className="mt-1 text-xs text-slate-500">{item.author_email ?? item.author_id} · {formatDate(item.created_at)}</p>
                      </li>
                    ))}
                  </ul>
                  <form onSubmit={submitNote} className="mt-3 space-y-2">
                    <textarea
                      className="min-h-20 w-full rounded border border-slate-300 p-2 text-sm"
                      placeholder="Ajouter une note interne"
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                    />
                    <button type="submit" className="rounded border border-slate-300 px-3 py-2 text-sm" disabled={noteMutation.isPending}>
                      Ajouter la note
                    </button>
                    {noteMutation.isError && <p className="text-sm text-red-700">{errorMessage(noteMutation.error)}</p>}
                  </form>
                </section>

                <section className="rounded-lg border border-slate-200 bg-white p-4">
                  <h3 className="font-semibold">Historique</h3>
                  <ul className="mt-2 space-y-2 text-sm">
                    {detail.events.slice().reverse().map((event) => (
                      <li key={event.id} className="flex flex-wrap justify-between gap-2 border-b border-slate-100 pb-2">
                        <span>{EVENT_LABELS[event.action] ?? event.action} · {event.actor_email ?? event.actor_id}</span>
                        <span className="text-slate-500">{formatDate(event.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              </>
            )}
          </div>
        </section>
      </div>
    </main>
  );
};

export const Route = createFileRoute("/")({ component: Home });
