-- Two mailing-list fixes:
--   * Signing up again after unsubscribing puts the address back on the list. It used to stay off
--     while the page said "Subscribed".
--   * The unsubscribe page works with the site's public key. The random code in the email link is
--     the proof, so anon may run unsubscribe_by_token. It still cannot read emails or codes.

create or replace function public.subscribe(p_email text)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_email   text := lower(btrim(coalesce(p_email, '')));
  v_hdr     json := nullif(current_setting('request.headers', true), '')::json;
  v_ip      text := coalesce(
                      nullif(v_hdr ->> 'cf-connecting-ip', ''),
                      nullif(btrim(split_part(coalesce(v_hdr ->> 'x-forwarded-for', ''), ',', 1)), ''),
                      'unknown');
  v_allowed boolean;
begin
  if length(v_email) > 254 or v_email !~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$' then
    raise exception 'invalid email' using errcode = '22023';
  end if;

  v_allowed := (public.check_and_increment_usage('ip:' || md5('msai-rl-v1:' || v_ip), 'subscribe', 10, 1) ->> 'allowed')::boolean;
  if not v_allowed then
    raise exception 'too many requests' using errcode = '54000';
  end if;

  insert into public.subscriptions (email) values (v_email)
  on conflict (email) do update
    set active = true, subscribed_at = now(), unsubscribed_at = null
    where subscriptions.active is not true;
end;
$$;

grant execute on function public.unsubscribe_by_token(uuid) to anon;
