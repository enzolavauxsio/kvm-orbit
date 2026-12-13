"""Cloud-Init VM template catalog management routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..audit import record_audit
from ..auth import require_role
from ..database import get_db
from ..drivers.factory import get_driver
from ..models import User, VMTemplate
from ..schemas import VMTemplateCreate, VMTemplateOut

router = APIRouter(prefix="/api/v1/templates", tags=["Templates Cloud-Init"])


@router.get("", response_model=list[VMTemplateOut])
def list_templates(_: User = Depends(require_role("viewer")), db: Session = Depends(get_db)):
    return db.query(VMTemplate).order_by(VMTemplate.id.asc()).all()


@router.post("", response_model=VMTemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: VMTemplateCreate,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    if db.query(VMTemplate).filter(VMTemplate.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Le template '{payload.name}' existe déjà")

    tpl = VMTemplate(**payload.model_dump(), is_builtin=False)
    db.add(tpl)
    db.commit()
    db.refresh(tpl)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="TEMPLATE_CREATE",
        target_type="template",
        target_id=tpl.name,
        status="success",
        details=tpl.base_image_url,
        client_ip=client_ip,
    )
    return tpl


@router.post("/{template_name}/prepare")
def prepare_template_image(
    template_name: str,
    pool_name: str = "default",
    request: Request = None,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request and request.client else ""
    tpl = db.query(VMTemplate).filter(VMTemplate.name == template_name).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Template '{template_name}' introuvable")
    result = get_driver().ensure_base_image(pool_name, tpl.base_image_volume, tpl.base_image_url)
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="TEMPLATE_PREPARE",
        target_type="template",
        target_id=tpl.name,
        status="success",
        details=f"pool={pool_name}, cached={result.get('cached')}",
        client_ip=client_ip,
    )
    return result


@router.delete("/{template_name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    template_name: str,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else ""
    tpl = db.query(VMTemplate).filter(VMTemplate.name == template_name).first()
    if not tpl:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template introuvable")
    if tpl.is_builtin:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Impossible de supprimer un template intégré")
    db.delete(tpl)
    db.commit()
    record_audit(
        db=db,
        username=admin.username,
        role=admin.role,
        action="TEMPLATE_DELETE",
        target_type="template",
        target_id=template_name,
        status="success",
        client_ip=client_ip,
    )
