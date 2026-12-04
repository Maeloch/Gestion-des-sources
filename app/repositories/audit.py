"""Repository pour les logs d'audit."""
from datetime import datetime
from sqlalchemy.orm import Session
from typing import Optional, List
from app.models.audit import AuditLogDB, AuditLogCreate
from app.security.client_ip import get_client_ip


class AuditRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_all(
        self,
        limit: int = 100,
        debut: Optional[datetime] = None,
        fin: Optional[datetime] = None,
    ) -> List[AuditLogDB]:
        """Liste les entrées (plus récentes en premier), optionnellement
        restreintes à une plage de dates -- ajouté le 04/12/2026 (CDC §8 :
        filtrage par période).

        La plage est incluse aux deux bornes : `debut` au début de son
        jour, `fin` en fin de son jour (les deux dates étant des objets
        `datetime` déjà calés par l'appelant -- voir les routes)."""
        requete = self.db.query(AuditLogDB)
        if debut is not None:
            requete = requete.filter(AuditLogDB.timestamp >= debut)
        if fin is not None:
            requete = requete.filter(AuditLogDB.timestamp <= fin)
        return requete.order_by(AuditLogDB.timestamp.desc()).limit(limit).all()

    def get_by_source(self, source_id: str, limit: int = 100) -> List[AuditLogDB]:
        return self.db.query(AuditLogDB).filter(AuditLogDB.id_source == source_id).order_by(AuditLogDB.timestamp.desc()).limit(limit).all()

    def create(self, audit_log: AuditLogCreate) -> AuditLogDB:
        db_audit_log = AuditLogDB(**audit_log.model_dump(exclude={"ip_address"}))
        # Fait correspondre automatiquement utilisateur_id au nom déjà
        # renseigné (31/08/2026) : centralisé ici plutôt que sur chacun
        # des nombreux points d'appel (sources, radionucléides,
        # utilisateurs...), qui n'ont pas besoin d'être modifiés -- le nom
        # correspond toujours à un compte réel pour une action en direct
        # (current_user.username), donc cette correspondance réussit
        # systématiquement dans ce cas. Ne s'applique qu'aux nouvelles
        # actions ; les données déjà en base sont traitées par la
        # migration dédiée (voir services/utilisateurs_historiques.py).
        if db_audit_log.utilisateur:
            from app.repositories.user import UserRepository
            correspondant = UserRepository(self.db).get_by_username(db_audit_log.utilisateur)
            if correspondant:
                db_audit_log.utilisateur_id = correspondant.id
        # 04/12/2026 (CDC §8) : adresse IP de l'opérateur, lue depuis le
        # contexte de la requête en cours (posé par le middleware, voir
        # app/security/client_ip.py) : aucun point d'appel n'a à la
        # renseigner. Hors requête HTTP (scripts), c'est None.
        db_audit_log.ip_address = get_client_ip()
        self.db.add(db_audit_log)
        self.db.commit()
        self.db.refresh(db_audit_log)
        return db_audit_log
