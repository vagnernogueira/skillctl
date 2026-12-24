"""Expire approved fragments in place without syncing unrelated catalog edits."""
from datetime import datetime, timezone
import json
import re

import skillctl as sc
from lifecycle import instructions as ins

PREFIX = "skillctl:temporary"
BLOCK = re.compile(
    r"\n\n<!-- skillctl:temporary ([a-z0-9-]+) ([a-z0-9-]+) (\S+) -->\n"
    r".*?\n<!-- /skillctl:temporary -->", re.S)


def now():
    return datetime.now(timezone.utc)


def rules(config, profile, at):
    entries = config.get("temporary", [])
    sc.check(isinstance(entries, list), "Use [[temporary]]")
    seen = set()
    result = []
    for entry in entries:
        sc.check(isinstance(entry, dict) and entry.keys() <= {"name", "expires", "profiles", "clients"},
                 "Campos de temporary inválidos")
        name, until = entry.get("name"), entry.get("expires")
        sc.check(sc.name_ok(name) and name not in seen, "Nome temporário inválido ou duplicado")
        seen.add(name)
        sc.check(isinstance(until, datetime) and until.utcoffset() is not None,
                 f"{name}: expires requer data e hora TOML com fuso")
        for key, allowed in (("profiles", config["profiles"]), ("clients", ins.TARGETS)):
            items = entry.get(key, list(allowed))
            sc.check(isinstance(items, list) and items and
                     all(isinstance(x, str) and x in allowed for x in items),
                     f"{name}: {key} inválido")
        if profile in entry.get("profiles", [profile]):
            result.append(dict(name=name, expires=until.isoformat(), active=at < until,
                               clients=entry.get("clients", list(ins.TARGETS))))
    return result


def wrap(profile, rule, text):
    sc.check(text and PREFIX not in text, "Texto temporário vazio ou com marcador reservado")
    return (f"<!-- {PREFIX} {profile} {rule['name']} {rule['expires']} -->\n"
            f"{text}\n<!-- /{PREFIX} -->")


def remove_due(original, profile, at):
    """Only remove complete fragments inside an intact managed block."""
    if ins.START not in original or PREFIX not in original:
        return original, []
    rest = original.partition(ins.START)[2]
    current = rest.partition(ins.END)[0]
    body = current.partition("\n")[2].replace("\r\n", "\n")
    sc.check(ins.compose(original, body) == original, "Bloco divergente")
    matches = list(BLOCK.finditer(body))
    sc.check(body.count(PREFIX) == len(matches) * 2, "Marcador temporário inválido")
    expired = []

    def replace(match):
        owner, name, stamp = match.groups()
        until = datetime.fromisoformat(stamp)
        sc.check(until.utcoffset() is not None, "Prazo sem fuso")
        if owner == profile and at >= until:
            expired.append(name)
            return ""
        return match[0]

    clean = BLOCK.sub(replace, body)
    return (ins.compose(original, clean) if expired else original), expired


def expire(home, profile, clients=None, apply=False):
    sc.check(sc.name_ok(profile), "Perfil inválido")
    at = now()
    rows = []
    for client, relative in ins.TARGETS.items():
        if clients and client not in clients:
            continue
        target = home / relative
        row = dict(cliente=client, vencidas=[])
        rows.append(row)
        try:
            if not sc.directory(target.parent) or not sc.info(target):
                continue
            old = ins.read(target)
            new, row["vencidas"] = remove_due(old, profile, at)
            if apply and new != old:
                token = ins.digest(json.dumps([relative, ins.digest(old), ins.digest(new)]))
                ins.publish(home, [(target, old, new)], token)
                row.update(historico=token, aplicado=True)
        except (OSError, ValueError) as exc:
            row["erro"] = str(exc)
    return dict(perfil=profile, instrucoes=rows, ok=not any("erro" in r for r in rows))


def run(home, args):
    if args.apply:
        state = home / ".skillctl"
        sc.directory(state, True)
        with sc.lock(state / "lock"):
            result = expire(home, args.profile, args.client, True)
    else:
        result = expire(home, args.profile, args.client)
    print(json.dumps(result, ensure_ascii=args.json, indent=None if args.json else 2))
    return int(not result["ok"])
