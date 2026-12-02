"""GET-only suites need a TLS tunnel, while business writes remain forbidden."""

import ipaddress

import pytest

from app.aiqe.drivers.browser_egress_proxy import BrowserEgressProxy
from app.aiqe.security.safe_target import SafeTargetValidator, TargetDenied
from app.aiqe.security.target_policy import PolicyDecision, TargetPolicy


def test_get_only_https_transport_keeps_host_and_write_guards():
    policy = TargetPolicy(decision=PolicyDecision.ALLOW, allowed_hosts=("test.example",),
                          allowed_ports=(443,), allowed_methods=("GET", "HEAD"))
    validator = SafeTargetValidator(resolver=lambda host, port: [ipaddress.ip_address("8.8.8.8")])
    proxy = BrowserEgressProxy(policy=policy, validator=validator)
    assert proxy.validate_target(authority="test.example:443", default_port=443,
                                 method="CONNECT", kind="https")[0] == "test.example"
    with pytest.raises(TargetDenied, match="HOST_NOT_ALLOWED"):
        proxy.validate_target(authority="other.example:443", default_port=443, method="CONNECT", kind="https")
    with pytest.raises(TargetDenied, match="PORT_NOT_ALLOWED"):
        proxy.validate_target(authority="test.example:444", default_port=443, method="CONNECT", kind="https")
    with pytest.raises(TargetDenied, match="METHOD_NOT_ALLOWED"):
        validator.validate("https://test.example/", policy, method="POST")
    assert policy.allowed_methods == ("GET", "HEAD")
