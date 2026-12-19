"""Recibos privados de revisão. Não substituem a análise nem autorizam alertas."""
from datetime import datetime, timezone
import json
from pathlib import Path

import skillctl as ctl
from .recipe import digest, encode, hashes
from .transaction import read


def receipt(home, name, fingerprint):
    return home.absolute() / ".skillctl" / "reviews" / name / (fingerprint + ".json")


def annotate(home, name, spec, files, row):
    # A revisão da origem continua válida quando só muda a publicação.
    requirements = {k: v for k, v in spec.items() if k != "release"}
    inputs = dict(name=name, source=hashes(files), spec=requirements, findings=row["findings"],
                  scanner=digest(Path(__file__).with_name("audit.py").read_bytes()))
    fingerprint = digest(encode(inputs))
    path = receipt(home, name, fingerprint)
    raw = read(path)
    if raw is not None:
        data = json.loads(raw)
        ctl.check(isinstance(data, dict) and data.get("sha256") == fingerprint
                  and data.get("name") == name and data.get("reason") and data.get("date"),
                  "Registro de revisão inválido")
    row.update(audit_sha256=fingerprint, reviewed=raw is not None)


def review(args, home):
    from .health import audit_one
    name = args.name
    row, safe = audit_one(name, args.profile, home)
    ctl.check(safe and row["status"] == "review", "Revisão bloqueada, inválida ou excluída")
    ctl.check(args.reason and args.reason.strip() and len(args.reason) <= 500, "Informe --reason (1 a 500 caracteres)")
    fingerprint = row["audit_sha256"]
    path = receipt(home, name, fingerprint)
    result = dict(command="review", nome=name, arquivo=str(path), perfil=args.profile,
                  checkout=str(ctl.BASE), auditoria=row, motivo=args.reason, aplicado=False)
    result["plano"] = digest(encode(result))
    if not args.dry_run:
        ctl.check(args.expect_plan == result["plano"], "Plano mudou. Revise a auditoria.")
        if not row["reviewed"]:
            ctl.directory(path.parent, True)
            ctl.check(not ctl.info(path), "Registro ocupado")
            ctl.atomic(path, json.dumps(dict(name=name, sha256=fingerprint, reason=args.reason,
                                            date=datetime.now(timezone.utc).isoformat())))
        result["aplicado"] = True
    return result
