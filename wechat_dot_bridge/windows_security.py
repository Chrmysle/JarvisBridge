"""Windows ACL policy for private, local NTFS state."""

from functools import lru_cache

import ntsecuritycon
import pywintypes
import win32api
import win32file
import win32security


@lru_cache(maxsize=1)
def _principals():
    handle = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    try:
        user, _ = win32security.GetTokenInformation(handle, win32security.TokenUser)
    finally:
        handle.Close()
    system = win32security.CreateWellKnownSid(win32security.WinLocalSystemSid, None)
    administrators = win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)
    return user, system, administrators


def create_directory(path):
    user, system, administrators = _principals()
    acl = win32security.ACL()
    inheritance = win32security.OBJECT_INHERIT_ACE | win32security.CONTAINER_INHERIT_ACE
    for principal in (user, system, administrators):
        acl.AddAccessAllowedAceEx(win32security.ACL_REVISION, inheritance, ntsecuritycon.FILE_ALL_ACCESS, principal)
    attributes = pywintypes.SECURITY_ATTRIBUTES()
    descriptor = attributes.SECURITY_DESCRIPTOR
    descriptor.SetSecurityDescriptorOwner(user, False)
    descriptor.SetSecurityDescriptorDacl(True, acl, False)
    descriptor.SetSecurityDescriptorControl(win32security.SE_DACL_PROTECTED, win32security.SE_DACL_PROTECTED)
    try:
        win32file.CreateDirectory(str(path), attributes)
    except pywintypes.error as error:
        if error.winerror == 183:
            raise FileExistsError(str(path)) from None
        raise OSError("private_directory_unavailable") from None


def is_private(path):
    try:
        descriptor = win32security.GetNamedSecurityInfo(
            str(path), win32security.SE_FILE_OBJECT,
            win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION,
        )
        user, system, administrators = _principals()
        if descriptor.GetSecurityDescriptorOwner() != user:
            return False
        acl = descriptor.GetSecurityDescriptorDacl()
        if acl is None:
            return False
        allowed = (user, system, administrators)
        return all(
            len(ace) == 3 and ace[0][0] == win32security.ACCESS_ALLOWED_ACE_TYPE and ace[2] in allowed
            for ace in (acl.GetAce(index) for index in range(acl.GetAceCount()))
        )
    except pywintypes.error:
        return False
