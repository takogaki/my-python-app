"""Redis leases and atomic queue reservations shared by ASGI workers."""
import asyncio
import json
import random
import time
import uuid

from redis.exceptions import WatchError

from .config import max_call_seconds, reconnect_seconds, relax_seconds
from .preferences import InvalidPreferences, normalize, relaxed

PREFIX = "random_call:v2:"
QUEUE = PREFIX + "waiting"
LEASE = 35
SCAN_SIZE = 96


def key(kind, user):
    return f"{PREFIX}{kind}:{user}"


class MatchStore:
    def __init__(self, redis):
        self.redis = redis

    async def find(self, user, channel, eligible, preferences, manual_relax=False, search_id=""):
        owner = key("owner", user)
        busy = key("busy", user)
        for _ in range(12):
            try:
                async with self.redis.pipeline() as pipe:
                    await pipe.watch(QUEUE, owner, busy)
                    if await pipe.get(owner) != channel or await pipe.exists(busy):
                        return None, False
                    now = time.time()
                    filters_key = key("filters", user)
                    await pipe.watch(filters_key)
                    previous = await pipe.get(filters_key)
                    previous = json.loads(previous) if previous else {}
                    same = (
                        previous.get("owner") == channel and previous.get("filters") == preferences
                        and previous.get("search", "") == search_id
                    )
                    requested = {
                        "owner": channel, "filters": preferences, "search": search_id,
                        "manual": bool(same and (previous.get("manual") or manual_relax)),
                    }
                    score = await pipe.zscore(QUEUE, user) if same else None
                    since = score if score is not None else now
                    effective, loosened = effective_filters(requested, since, now)
                    cursor_key = key("scan", user)
                    offset = int(await pipe.get(cursor_key) or 0) if same else 0
                    total = await pipe.zcard(QUEUE)
                    if offset >= total:
                        offset = 0
                    rows = await pipe.zrange(QUEUE, offset, offset + SCAN_SIZE - 1, withscores=True)
                    waiting = dict(rows)
                    members = [candidate for candidate in waiting if candidate != user]
                    records = await pipe.mget([key("filters", candidate) for candidate in members]) if members else []
                    owners = await pipe.mget([key("owner", candidate) for candidate in members]) if members else []
                    stale, candidates, strict_candidates = [], {}, {}
                    for candidate, owner_record, record in zip(members, owners, records):
                        selected = json.loads(record) if record else {}
                        if not owner_record or selected.get("owner") != owner_record:
                            stale.append(candidate)
                        else:
                            try:
                                selected["filters"] = normalize(selected.get("filters"), check_catalog=False)
                            except InvalidPreferences:
                                stale.append(candidate)
                                continue
                            strict_candidates[candidate] = selected["filters"]
                            candidates[candidate] = effective_filters(selected, waiting[candidate], now)[0]
                    suitable = await eligible(effective, candidates) if candidates else set()
                    strict = suitable
                    if suitable and (loosened or any(
                        candidates[candidate] != strict_candidates[candidate] for candidate in suitable
                    )):
                        strict = await eligible(preferences, {
                            candidate: strict_candidates[candidate] for candidate in suitable
                        })
                    last = await pipe.get(key("last", user))
                    fresh = [candidate for candidate in members if candidate in suitable and candidate != last]
                    preferred = [candidate for candidate in fresh if candidate in strict]
                    fallback = [candidate for candidate in fresh if candidate not in strict]
                    if last in strict and not preferred:
                        preferred = [last]
                    elif not fresh and last in suitable:
                        fallback = [last]
                    cohort = []
                    for group in (preferred[:8], fallback[:8]):
                        if group and now - waiting[group[0]] < 45:
                            random.shuffle(group)
                        cohort.extend(group)
                    for partner in cohort:
                        peer_owner = key("owner", partner)
                        peer_busy = key("busy", partner)
                        peer_filters = key("filters", partner)
                        await pipe.watch(peer_owner, peer_busy, peer_filters)
                        peer_channel = await pipe.get(peer_owner)
                        snapshot = members.index(partner)
                        if (peer_channel != owners[snapshot] or await pipe.exists(peer_busy)
                                or await pipe.get(peer_filters) != records[snapshot]):
                            continue
                        local_filters, peer_filters_effective = (
                            (preferences, strict_candidates[partner]) if partner in strict
                            else (effective, candidates[partner])
                        )
                        if partner not in await eligible(local_filters, {partner: peer_filters_effective}):
                            continue
                        call = {
                            "id": str(uuid.uuid4()),
                            "expires_at": now + max_call_seconds(),
                            "users": [user, partner],
                            "channels": [channel, peer_channel],
                            "searches": [search_id, json.loads(records[snapshot]).get("search", "")],
                            "sharing": [preferences["share_job"], candidates[partner]["share_job"]],
                            "criteria": [local_filters, peer_filters_effective],
                            "purpose": preferences["purpose"] if preferences["purpose"] == candidates[partner]["purpose"] else "",
                            "relaxed": [local_filters != preferences, peer_filters_effective != strict_candidates[partner]],
                        }
                        payload = json.dumps(call)
                        pipe.multi()
                        pipe.zrem(QUEUE, user, partner, *stale)
                        pipe.delete(filters_key, peer_filters, cursor_key, key("scan", partner))
                        pipe.set(busy, payload, ex=reconnect_seconds() + 15)
                        pipe.set(peer_busy, payload, ex=reconnect_seconds() + 15)
                        pipe.set(key("last", user), partner, ex=86400)
                        pipe.set(key("last", partner), user, ex=86400)
                        await pipe.execute()
                        return call, loosened
                    pipe.multi()
                    if stale:
                        pipe.zrem(QUEUE, *stale)
                    pipe.zadd(QUEUE, {user: since})
                    pipe.set(filters_key, json.dumps(requested), ex=LEASE)
                    pipe.set(cursor_key, offset + SCAN_SIZE, ex=LEASE)
                    await pipe.execute()
                    return None, loosened
            except WatchError:
                await asyncio.sleep(random.uniform(.001, .015))
        raise MatchBusy


def effective_filters(record, since, now):
    preferences = record["filters"]
    ready = (
        preferences.get("mode", "priority") == "priority"
        and (record["manual"] or preferences["auto_relax"])
        and now - since >= relax_seconds()
    )
    return (relaxed(preferences), True) if ready and relaxed(preferences) != preferences else (preferences, False)


class MatchBusy(Exception):
    pass


# Queue scores retain original arrival order. The owner lease determines liveness.
RENEW = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('EXPIRE', KEYS[1], ARGV[2])
redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[3])
return 1
"""

RELEASE = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('ZREM', KEYS[2], ARGV[2])
redis.call('DEL', KEYS[3], KEYS[4])
if ARGV[3] == '1' then redis.call('DEL', KEYS[1]) end
return 1
"""

END = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1])
if redis.call('GET', KEYS[2]) == ARGV[1] then redis.call('DEL', KEYS[2]) end
return 1
"""

EXTEND_CALL = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] or redis.call('GET', KEYS[2]) ~= ARGV[1] then return 0 end
redis.call('EXPIRE', KEYS[1], ARGV[2])
redis.call('EXPIRE', KEYS[2], ARGV[2])
return 1
"""

PRUNE = """
local removed = 0
for _, id in ipairs(ARGV) do
    if redis.call('EXISTS', KEYS[2] .. id) == 0 or redis.call('EXISTS', KEYS[3] .. id) == 0 then
        removed = removed + redis.call('ZREM', KEYS[1], id)
    end
end
return removed
"""

END_OWNED = "if redis.call('GET', KEYS[3]) ~= ARGV[2] then return 0 end\n" + END


async def resume_call(redis, user, channel, call_id, permitted):
    own_busy = key("busy", user)
    owner = key("owner", user)
    presence = key("presence", user)
    for _ in range(8):
        try:
            async with redis.pipeline() as pipe:
                await pipe.watch(own_busy, owner, presence)
                raw = await pipe.get(own_busy)
                if not raw:
                    return None
                call = json.loads(raw)
                if call["id"] != call_id or time.time() >= call["expires_at"] or user not in call["users"]:
                    return None
                index = call["users"].index(user)
                if await pipe.get(presence) != call["channels"][index]:
                    return None
                partner = call["users"][1 - index]
                peer_busy = key("busy", partner)
                await pipe.watch(peer_busy)
                if await pipe.get(peer_busy) != raw or not await permitted(partner):
                    return None
                call["channels"][index] = channel
                updated = json.dumps(call)
                pipe.multi()
                pipe.set(owner, channel, ex=LEASE)
                pipe.set(presence, channel, ex=reconnect_seconds())
                pipe.set(own_busy, updated, ex=reconnect_seconds() + 15)
                pipe.set(peer_busy, updated, ex=reconnect_seconds() + 15)
                await pipe.execute()
                return call
        except WatchError:
            await asyncio.sleep(.01)
    return None

END_BY_ID = """
local raw = redis.call('GET', KEYS[1])
if not raw or cjson.decode(raw).id ~= ARGV[1] then return false end
redis.call('DEL', KEYS[1])
if redis.call('GET', KEYS[2]) == raw then redis.call('DEL', KEYS[2]) end
return raw
"""
