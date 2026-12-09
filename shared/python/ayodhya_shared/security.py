from enum import StrEnum

class Role(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    POLICY_MAKER = "POLICY_MAKER"
    POLICY_APPROVER = "POLICY_APPROVER"
    SM = "SM"
    BM = "BM"
