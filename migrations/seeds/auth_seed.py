"""Seed data of migration 0001 (agent.md 13.4, 13.5, 13.7)."""

SA, AD, HQ, ZO, PI, MO, PO, VW = (
    "super_admin", "admin", "hqo", "zonal_operation", "plant_incharge",
    "maintenance_officer", "planning_officer", "viewer",
)  # fmt: skip
ALL_ROLES = [SA, AD, HQ, ZO, PI, MO, PO, VW]

# Columns: role_code, role_name, scope_level.
ROLES = [
    (SA, "Super Admin", "all"),
    (AD, "Admin", "all"),
    (HQ, "HQO", "all"),
    (ZO, "Zonal Operation", "zone"),
    (PI, "Plant Incharge", "plant"),
    (MO, "Maintenance Officer", "plant"),
    (PO, "Planning Officer", "plant"),
    (VW, "Viewer", "assigned"),
]

# permission_code -> (description, roles that hold it)
PERMISSIONS: dict[str, tuple[str, list[str]]] = {
    "analytics.view": ("Dashboards, scales, reports, export, connection status, breaches", ALL_ROLES),
    "ticket.view": ("See tickets", ALL_ROLES),
    "ticket.create": ("Raise, comment, attach, edit an open ticket", [SA, AD, PI, MO, PO]),
    "ticket.progress": ("Record acknowledgement, resolve", [SA, AD, PI, MO, PO]),
    "ticket.close": ("Close and reopen tickets", [SA, AD, PI]),
    "spares.view": ("Part master, stock, rates, limits and analytics of all plants", ALL_ROLES),
    "spares.transact": ("Receipt, issue, reversal", [SA, AD, PI, MO]),
    "spares.manage": ("Part master, rate contracts, limits, agreement items, rates", [SA, AD]),
    "carousel.view": ("See carousel configuration", [SA, AD, PI, MO]),
    "carousel.units.edit": ("Edit gd_heads, pt_heads, vision_units", [SA, AD, MO]),
    "carousel.manage": ("All carousel configuration", [SA, AD]),
    "plant.manage": ("Plants, regions, zones, connections", [SA, AD]),
    "plant.schema_variant.manage": ("Set a plant's schema variant, edit variant display names", [SA]),
    "code_table.view": ("See code tables", [SA, AD]),
    "code_table.manage": ("New code table version, activate", [SA, AD]),
    "user.manage_plant": ("Users of the own plant, three officer roles", [SA, AD, PI]),
    "user.manage_all": ("All users, roles and scopes", [SA, AD]),
    "role.assign_super_admin": ("Assign or remove Super Admin", [SA]),
    "role.manage": ("Role permissions and role menus", [SA, AD]),
    "settings.manage": ("Settings, timers, retention, who may edit a setting", [SA, AD]),
    "sync.manage": ("Probe now, rewind, resolve sync errors", [SA, AD]),
    "contact.manage": ("OEM contacts, recipients, escalation matrix, categories, equipment types", [SA, AD]),
    "alert_rule.manage": ("Create, edit and switch alert rules", [SA, AD]),
    "template.manage": ("Mail templates, outbox, resend", [SA, AD]),
    "import.run": ("Bulk upload, with the edit permission of the entity", [SA, AD]),
    "audit.view": ("Audit log", [SA, AD]),
}

# (menu_code, parent_code, label, route, icon, sort_order, is_active). is_active = delivered in this phase.
MENUS: list[tuple[str, str | None, str, str | None, str, int, bool]] = [
    ("operations", None, "LPG Operations", "/operations", "DashboardOutlined", 10, False),
    ("dashboard", None, "Production Dashboard", "/dashboard", "AreaChartOutlined", 20, False),
    ("hourly_production", None, "Hourly Production", "/hourly-production", "ClockCircleOutlined", 30, False),
    ("scale_efficiency", None, "Scale Efficiency", "/scale-efficiency", "ColumnHeightOutlined", 40, False),
    ("filling_statistics", None, "Filling Statistics", "/filling-statistics", "BarChartOutlined", 50, False),
    ("performance_report", None, "Performance Report", "/reports/performance", "FileTextOutlined", 60, False),
    ("consolidated_report", None, "Consolidated Report", "/reports/consolidated", "TableOutlined", 70, False),
    ("connection_status", None, "Connection Status", "/connection-status", "ApiOutlined", 80, False),
    ("head_timer_breaches", None, "Head Timer Breaches", "/head-timer/breaches", "AlertOutlined", 90, False),
    ("nonfunctional_units", None, "Non-functional Units", "/head-timer/nonfunctional", "StopOutlined", 100, False),
    ("ticketing_dashboard", None, "Ticketing Dashboard", "/tickets", "ProfileOutlined", 110, False),
    ("create_ticket", None, "Create Ticket", "/tickets/new", "PlusCircleOutlined", 120, False),
    ("spares_stock", None, "Spares: Stock and Parts", "/spares/stock", "ToolOutlined", 130, False),
    ("spares_contracts", None, "Spares: Rate Contracts", "/spares/contracts", "AuditOutlined", 140, False),
    ("spares_analytics", None, "Spares: Analytics", "/spares/analytics", "LineChartOutlined", 150, False),
    ("spares_oem_report", None, "Spares: OEM Follow-up Report", "/spares/oem-follow-up", "FileSearchOutlined", 160, False),
    ("spares_receipt_issue", None, "Spares: Receipt / Issue", "/spares/transactions", "SwapOutlined", 170, False),
    ("my_plant_units", None, "My Plant: Carousel Units", "/my-plant/units", "SettingOutlined", 180, False),
    ("my_plant_users", None, "My Plant: Users", "/my-plant/users", "TeamOutlined", 190, True),
    ("admin", None, "Admin", None, "SafetyCertificateOutlined", 200, True),
    ("admin_users", "admin", "Admin: Users", "/admin/users", "UserOutlined", 201, True),
    ("admin_roles", "admin", "Admin: Roles and Menus", "/admin/roles", "KeyOutlined", 202, True),
    ("admin_settings", "admin", "Admin: Timers and Settings", "/admin/settings", "ControlOutlined", 203, True),
    ("admin_audit_log", "admin", "Admin: Audit Log", "/admin/audit-log", "HistoryOutlined", 204, True),
    ("admin_plants", "admin", "Admin: Plant Master", "/admin/plants", "BankOutlined", 210, False),
    ("admin_schema_variants", "admin", "Admin: Schema Variants", "/admin/schema-variants", "DatabaseOutlined", 211, False),
    ("admin_carousels", "admin", "Admin: Carousel Config", "/admin/carousels", "SyncOutlined", 212, False),
    ("admin_code_tables", "admin", "Admin: Code Tables", "/admin/code-tables", "NumberOutlined", 213, False),
    ("admin_sync_monitor", "admin", "Admin: Sync Monitor", "/admin/sync", "CloudSyncOutlined", 214, False),
    ("admin_bulk_upload", "admin", "Admin: Bulk Upload", "/admin/imports", "UploadOutlined", 215, False),
    ("admin_contacts", "admin", "Admin: Escalation, OEM Contacts, Recipients, Categories, Equipment Types", "/admin/contacts", "ContactsOutlined", 220, False),
    ("admin_mail", "admin", "Admin: Mail Templates and Outbox", "/admin/mail", "MailOutlined", 221, False),
    ("admin_alert_rules", "admin", "Admin: Alert Rules", "/admin/alert-rules", "BellOutlined", 222, False),
]  # fmt: skip

_ADMIN_ONLY = [SA, AD]
_ROLES_OF_MENU: dict[str, list[str]] = {
    "create_ticket": [SA, AD, PI, MO, PO],
    "spares_receipt_issue": [SA, AD, PI, MO],
    "my_plant_units": [SA, AD, MO],
    "my_plant_users": [SA, AD, PI],
    "admin_schema_variants": [SA],
}


def roles_of_menu(menu_code: str) -> list[str]:
    if menu_code in _ROLES_OF_MENU:
        return _ROLES_OF_MENU[menu_code]
    if menu_code.startswith("admin"):
        return _ADMIN_ONLY
    return ALL_ROLES


ROLE_MENUS = [(role, code) for code, *_ in MENUS for role in roles_of_menu(code)]
