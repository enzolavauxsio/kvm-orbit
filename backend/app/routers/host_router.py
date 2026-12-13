"""Hypervisor host information and health endpoints."""

from fastapi import APIRouter, Depends

from ..auth import require_role
from ..drivers.factory import get_driver
from ..models import User
from ..schemas import HostInfoOut

router = APIRouter(prefix="/api/v1/host", tags=["Hyperviseur KVM"])


@router.get("/info", response_model=HostInfoOut)
def get_host_info(_: User = Depends(require_role("viewer"))):
    driver = get_driver()
    return driver.get_host_info()
