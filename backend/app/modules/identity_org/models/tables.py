"""Identity table-name aliases; physical tables use the identity_ prefix."""
IDENTITY_TABLE_NAMES = {
    name: f"identity_{name}"
    for name in (
        "users", "roles", "user_branch_roles", "branches", "role_permission",
        "access_audit", "org_bulk_imports",
    )
}
