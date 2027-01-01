from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    ads_id: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1000)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1000)
    new_password: str = Field(min_length=1, max_length=1000)


class ScopeItem(BaseModel):
    scope_type: str = Field(pattern="^(plant|zone)$")
    sap_id: str | None = None
    zone_code: str | None = None


class MenuItem(BaseModel):
    menu_code: str
    parent_code: str | None
    label: str
    route: str | None
    icon: str | None
    sort_order: int
    enabled: bool


class MeResponse(BaseModel):
    user_id: int
    ads_id: str
    full_name: str | None
    email: str | None
    roles: list[str]
    permissions: list[str]
    scopes: list[ScopeItem]
    sees_all_plants: bool
    menus: list[MenuItem]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    ads_id: str
    auth_source: str
    full_name: str | None
    email: str | None
    is_active: bool
    last_login_at: datetime | None
    roles: list[str] = []
    scopes: list[ScopeItem] = []


class UserPage(BaseModel):
    items: list[UserOut]
    page: int
    page_size: int
    total: int


class UserCreate(BaseModel):
    ads_id: str = Field(min_length=1, max_length=100)
    full_name: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=254)
    password: str | None = Field(default=None, max_length=1000, description="Local mode only")
    roles: list[str] = Field(default_factory=list)
    scopes: list[ScopeItem] = Field(default_factory=list)


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=254)
    is_active: bool | None = None


class RolesPut(BaseModel):
    roles: list[str]


class ScopesPut(BaseModel):
    scopes: list[ScopeItem]


class ResetPassword(BaseModel):
    new_password: str = Field(min_length=1, max_length=1000)


class LookupOut(BaseModel):
    user_id: int
    ads_id: str
    full_name: str | None
    has_scope: bool


class RoleOut(BaseModel):
    role_code: str
    role_name: str
    scope_level: str
    permissions: list[str]
    menus: list[str]


class PermissionsPut(BaseModel):
    permissions: list[str]


class MenusPut(BaseModel):
    menus: list[str]
