"""Routes pour les logs d'audit."""
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.models.audit import AuditLog, AuditLogDB
from app.repositories.audit import AuditRepository
from app.security.permissions import require_audit_access
from app.database import get_db

router = APIRouter(prefix="/audit", tags=["audit"])

# Fin de jour incluse : 23:59:59.999999 (représentée comme lendemain
# moins 1 microseconde, plus simple qu'un enum de fractions).
_FIN_DE_JOUR = timedelta(days=1) - timedelta(microseconds=1)


def parser_plage_dates(
    debut: Optional[str] = None,
    fin: Optional[str] = None,
) -> Tuple[Optional[datetime], Optional[datetime]]:
    """Transforme les paramètres `debut`/`fin` (dates AAAA-MM-JJ, format
    des champs `<input type="date">`) en bornes de plage sur le
    `timestamp` -- ajouté le 04/12/2026 (CDC §8 : filtrage par période).

    La plage couvre tout le jour aux deux bornes : `debut` au 00:00:00,
    `fin` à 23:59:59.999999. Une date invalide est refusée proprement
    (400) plutôt qu'ignorée silencieusement -- un filtre qu'on ne voit
    pas s'appliquer est pire qu'une erreur.

    Partagée entre la page HTML (`/audit` dans app/main.py) et l'API
    (`/audit/`) pour que les deux se comportent exactement pareil."""

    def _caler(valeur: Optional[str], debut_jour: bool) -> Optional[datetime]:
        if valeur is None or valeur == "":
            return None
        try:
            jour = datetime.strptime(valeur, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Date invalide (attendu AAAA-MM-JJ) : {valeur}",
            )
        return jour if debut_jour else jour + _FIN_DE_JOUR

    return _caler(debut, True), _caler(fin, False)


@router.get("/", response_model=List[AuditLog])
async def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=5000),
    debut: Optional[str] = Query(default=None, description="Premier jour inclus (AAAA-MM-JJ)"),
    fin: Optional[str] = Query(default=None, description="Dernier jour inclus (AAAA-MM-JJ)"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_audit_access),
):
    repo = AuditRepository(db)
    debut_d, fin_d = parser_plage_dates(debut, fin)
    return repo.get_all(limit=limit, debut=debut_d, fin=fin_d)
