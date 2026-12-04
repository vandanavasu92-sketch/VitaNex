"""Run new suites in one dedicated fresh DB; existing regression scripts stay separate."""
import argparse
from integration_support import session
from phase4_full_integration_test import run as phase4
from phase5_full_integration_test import run as phase5
from test_notification_security import run as security

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--phase',choices=['4','5','all'],default='all')
    args=p.parse_args()
    with session() as s:
        phase4(s)
        if args.phase!='4': phase5(s)
        if args.phase=='all': security(s)

if __name__=='__main__': main()
