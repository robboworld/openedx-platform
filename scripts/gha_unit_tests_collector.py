import argparse
import json
import sys


def get_all_unit_test_shards():
    unit_tests_json = '.github/workflows/unit-test-shards.json'
    with open(unit_tests_json) as file:
        unit_test_workflow_shards = json.load(file)

    return unit_test_workflow_shards


def get_unit_test_modules(module_name="lms"):
    """Collect shared packages once, preferring LMS except for Studio-only apps."""
    shards = get_all_unit_test_shards().values()
    lms = {path for shard in shards if shard['settings'] == 'lms.envs.test' for path in shard['paths']}
    if module_name == 'lms':
        return lms
    cms = {path for shard in shards if shard['settings'] == 'cms.envs.test' for path in shard['paths']}
    return cms - lms


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cms-only", action="store_true", default="")
    parser.add_argument("--lms-only", action="store_true", default="")
    argument = parser.parse_args()

    if not argument.cms_only and not argument.lms_only:
        print("Please specify --cms-only or --lms-only")
        sys.exit(1)

    modules = get_unit_test_modules("cms") if argument.cms_only else get_unit_test_modules("lms")
    paths_output = ' '.join(sorted(modules))
    print(paths_output)
