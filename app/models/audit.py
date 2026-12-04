"""Modèle pour les logs d'audit."""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum as SQLAlchemyEnum  # ← Utilise SQLAlchemyEnum
from sqlalchemy.orm import relationship
from pydantic import BaseModel, ConfigDict
from typing import Optional
from datetime import datetime
from enum import Enum as PyEnum  # ← Enum Python pour Pydantic
from app.database import Base

# Énumération pour les actions d'audit (Python Enum pour Pydantic)
class AuditAction(str, PyEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    UTILISATION = "UTILISATION"
    PESEE = "PESEE"
    EMPRUNT = "EMPRUNT"
    RETOUR = "RETOUR"
    IMPORT = "IMPORT"

# Modèle SQLAlchemy
class AuditLogDB(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    utilisateur = Column(String(50), nullable=False)
    # Voir consumption.py pour le raisonnement complet (même ajout,
    # 31/08/2026).
    utilisateur_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(SQLAlchemyEnum(AuditAction), nullable=False)  # ← Utilise SQLAlchemyEnum
    table_modifiee = Column(String(50), nullable=False)
    id_source = Column(String(50), nullable=True)
    champ_modifie = Column(String(50), nullable=True)
    valeur_avant = Column(String(255), nullable=True)
    valeur_apres = Column(String(255), nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    # Ajouté le 04/12/2026 (CDC §8) : adresse IP de l'opérateur au moment
    # de l'action (posée par le middleware, voir app/security/client_ip.py).
    # Nullable : les lignes antérieures au suivi n'en ont pas, et les
    # actions hors requête HTTP (scripts) non plus.
    ip_address = Column(String(64), nullable=True)
    utilisateur_lie = relationship("UserDB")

# Modèles Pydantic
class AuditLogBase(BaseModel):
    utilisateur: str
    action: AuditAction  # ← Utilise l'Enum Python ici
    table_modifiee: str
    id_source: Optional[str] = None
    champ_modifie: Optional[str] = None
    valeur_avant: Optional[str] = None
    valeur_apres: Optional[str] = None
    # Ajouté le 04/12/2026 : posé automatiquement par le répertoire
    # (AuditRepository.create) à partir du contexte de la requête en cours --
    # aucun point d'appel n'a à le renseigner.
    ip_address: Optional[str] = None

class AuditLogCreate(AuditLogBase):
    pass

class AuditLog(AuditLogBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    timestamp: datetime
