create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  title text not null default 'Nouvelle discussion',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.chat_messages (
  id bigint generated always as identity primary key,
  conversation_id uuid not null references public.conversations (id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists conversations_owner_updated_idx
  on public.conversations (owner_id, updated_at desc);

create index if not exists chat_messages_conversation_created_idx
  on public.chat_messages (conversation_id, created_at, id);

create or replace function public.touch_conversation_updated_at()
returns trigger
language plpgsql
as $$
begin
  update public.conversations
  set updated_at = now()
  where id = new.conversation_id;
  return new;
end;
$$;

drop trigger if exists chat_messages_touch_conversation
  on public.chat_messages;
create trigger chat_messages_touch_conversation
  after insert on public.chat_messages
  for each row execute function public.touch_conversation_updated_at();

alter table public.conversations enable row level security;
alter table public.chat_messages enable row level security;

drop policy if exists "Users can manage their conversations"
  on public.conversations;
create policy "Users can manage their conversations"
  on public.conversations
  for all
  to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));

drop policy if exists "Users can read messages in their conversations"
  on public.chat_messages;
create policy "Users can read messages in their conversations"
  on public.chat_messages
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.conversations
      where conversations.id = chat_messages.conversation_id
        and conversations.owner_id = (select auth.uid())
    )
  );
