"""Safe command-line entry point; explicit repository probe only."""

import argparse
import json
import sys

from . import __version__
from .config import ConfigurationError, load_settings


def main(argv=None):
    parser = argparse.ArgumentParser(description="SQL Server Monitoring Service")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--check", action="store_true", help="Check local runtime only")
    commands.add_argument("--validate-config", metavar="PATH", help="Validate local JSON without connecting")
    commands.add_argument("--check-repository", metavar="PATH", help="Explicitly probe approved central SQL Server")
    parser.add_argument("--expected-server", help="Approved SERVERPROPERTY ServerName for repository probe")
    args = parser.parse_args(argv)
    if args.expected_server and args.check_repository is None:
        parser.error("--expected-server requires --check-repository")
    if args.check_repository is not None:
        if not args.expected_server:
            parser.error("--check-repository requires --expected-server")
        if sys.version_info[:2] != (3, 13):
            print("Repository probe requires Python 3.13.", file=sys.stderr)
            return 1
        from .database import ConnectionCheckError, check_repository
        try:
            settings = load_settings(args.check_repository)
            identity = check_repository(settings.repository, args.expected_server)
        except (ConfigurationError, ConnectionCheckError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps({"status": "REPOSITORY_IDENTITY_VERIFIED", "major_version": identity.major_version, "monitoring_enabled": False}, indent=2))
        return 0
    if args.validate_config is not None:
        try:
            load_settings(args.validate_config)
        except ConfigurationError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps({"configuration_valid": True, "monitoring_enabled": False,
                          "database_connections_attempted": 0,
                          "status": "VALIDATION_ONLY"}, indent=2))
        return 0
    if not args.check:
        parser.print_help()
        return 0
    supported = sys.version_info[:2] == (3, 13)
    print(json.dumps({
        "application_version": __version__,
        "python_version": ".".join(map(str, sys.version_info[:3])),
        "runtime_supported": supported,
        "monitoring_enabled": False,
        "database_connections_attempted": 0,
        "status": "READY_FOR_DEVELOPMENT" if supported else "UNSUPPORTED_RUNTIME",
    }, indent=2))
    return 0 if supported else 1


if __name__ == "__main__":
    raise SystemExit(main())
