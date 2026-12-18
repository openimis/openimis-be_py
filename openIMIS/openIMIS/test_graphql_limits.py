import importlib.util
import sys
import unittest
from pathlib import Path

import graphene
from graphene import relay
from graphql import get_introspection_query, parse, validate

_MODULE_PATH = Path(__file__).with_name("graphql_limits.py")
_spec = importlib.util.spec_from_file_location("_graphql_limits_under_test", _MODULE_PATH)
graphql_limits = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = graphql_limits
_spec.loader.exec_module(graphql_limits)
QueryLimits = graphql_limits.QueryLimits
validation_rules = graphql_limits.validation_rules
check_query_limits = graphql_limits.check_query_limits

MOBILE_INSUREE_ENQUIRY = """
query GetInsureeInquire($chfId: String) {
  insurees(chfId: $chfId) {
    __typename
    edges { __typename node { __typename
      chfId lastName otherNames dob
      gender { __typename gender }
      photos { __typename folder filename photo }
      insureePolicies { __typename edges { __typename node { __typename
        policy { __typename
          product { __typename
            name code ceiling ceilingIp ceilingOp deductible deductibleIp deductibleOp
            maxNoAntenatal maxAmountAntenatal maxNoSurgery maxAmountSurgery
            maxNoConsultation maxAmountConsultation maxNoDelivery maxAmountDelivery
            maxNoHospitalization maxAmountHospitalization maxMembers maxNoVisits
            maxInstallments maxCeilingPolicy maxCeilingPolicyIp maxCeilingPolicyOp
            maxPolicyExtraMember maxPolicyExtraMemberIp maxPolicyExtraMemberOp
          }
          enrollDate expiryDate status value validityTo
        }
      } } }
    } }
  }
}
"""


class Item(graphene.ObjectType):
    class Meta:
        interfaces = (relay.Node,)

    code = graphene.String()
    name = graphene.String()
    parent = graphene.Field(lambda: Item)
    children = relay.ConnectionField(lambda: ItemConnection)


class ItemConnection(relay.Connection):
    class Meta:
        node = Item

    total_count = graphene.Int()


class Query(graphene.ObjectType):
    node = relay.Node.Field()
    items = relay.ConnectionField(ItemConnection, code=graphene.String())
    validate_item_code = graphene.Boolean(code=graphene.String())


SCHEMA = graphene.Schema(query=Query).graphql_schema

LIMITS = QueryLimits(
    max_depth=15,
    max_aliases=30,
    max_fields=1000,
    max_directives=20,
    max_complexity=250000,
    page_size=100,
    introspection=False,
)


def _errors(query, limits=LIMITS, variables=None):
    return [
        e.message
        for e in validate(SCHEMA, parse(query), validation_rules(variables, limits))
    ]


def _nested_parents(levels):
    return "items(first: 1) { edges { node { " + "parent { " * levels + "id" + " }" * levels + " } } }"


class QueryLimitsTest(unittest.TestCase):
    def assertRefused(self, query, fragment, **kwargs):
        errors = _errors(query, **kwargs)
        self.assertTrue(any(fragment in e for e in errors), errors)

    def assertAccepted(self, query, **kwargs):
        self.assertEqual(_errors(query, **kwargs), [])

    def test_a_frontend_page_query_passes(self):
        self.assertAccepted(
            """
            query GetItems($first: Int) {
              items(first: $first, code: "A") {
                totalCount
                pageInfo { hasNextPage hasPreviousPage startCursor endCursor }
                edges { node {
                  id code name
                  parent { id code parent { id code parent { id code } } }
                  children(first: 10) { edges { node { id code name parent { id } } } }
                } }
              }
              isValid: validateItemCode(code: "A")
            }
            """,
            variables={"first": 100},
        )

    def test_the_heaviest_frontend_query_passes(self):
        self.assertAccepted(
            """
            query ($code: String!) {
              items(code: $code) {
                totalCount
                pageInfo { hasNextPage hasPreviousPage startCursor endCursor }
                edges { node {
                  id code name
                  parent {
                    id code name
                    children { edges { node {
                      parent { id code name parent { id name } }
                    } } }
                  }
                } }
              }
            }
            """
        )

    def test_specification_rules_still_apply(self):
        self.assertRefused("{ noSuchField }", "Cannot query field 'noSuchField'")

    def test_depth(self):
        self.assertAccepted("{ " + _nested_parents(10) + " }")
        self.assertRefused("{ " + _nested_parents(24) + " }", "too deep")

    def test_depth_through_fragments(self):
        fragments = "".join(
            f"fragment F{i} on Item {{ parent {{ ...F{i + 1} }} }} " for i in range(20)
        ) + "fragment F20 on Item { id }"
        self.assertRefused(
            "{ items(first: 1) { edges { node { ...F0 } } } } " + fragments, "too deep"
        )

    def test_aliases(self):
        query = "{ " + " ".join(f"a{i}: validateItemCode(code: \"x\")" for i in range(30)) + " }"
        self.assertAccepted(query)
        query = "{ " + " ".join(f"a{i}: validateItemCode(code: \"x\")" for i in range(500)) + " }"
        self.assertRefused(query, "too many aliases")

    def test_field_count(self):
        fields = " ".join(["id code name"] * 400)
        self.assertRefused("{ items(first: 1) { edges { node { " + fields + " } } } }", "too many fields")

    def test_fragment_expansion_is_bounded(self):
        fragments = ["fragment F0 on Item { id code name }"] + [
            f"fragment F{i} on Item {{ ...F{i - 1} parent {{ ...F{i - 1} }} }}" for i in range(1, 30)
        ]
        self.assertRefused(
            "{ items(first: 1) { edges { node { ...F29 } } } } " + " ".join(fragments),
            "too many fields",
        )

    def test_fragment_cycle_does_not_hang(self):
        errors = _errors(
            "{ items(first: 1) { edges { node { ...A } } } } "
            "fragment A on Item { id ...B } fragment B on Item { code ...A }"
        )
        self.assertTrue(any("Cannot spread fragment" in e for e in errors), errors)

    def test_directives(self):
        directives = " ".join("@skip(if: false)" for _ in range(300))
        self.assertRefused("{ items(first: 1) " + directives + " { totalCount } }", "too many directives")

    def test_complexity_of_nested_pages(self):
        nested = (
            "{ items(first: %d) { edges { node { children(first: %d) { edges { node {"
            " children(first: %d) { edges { node { id code name } } } } } } } } } }"
        )
        self.assertAccepted(nested % (10, 10, 10))
        self.assertAccepted(nested % (100, 10, 10))
        self.assertRefused(nested % (100, 100, 100), "too complex")

    def test_complexity_uses_variable_page_sizes(self):
        query = (
            "query($n: Int) { items(first: $n) { edges { node {"
            " children(first: $n) { edges { node { children(first: $n) { edges { node { id } } } } } } } } } }"
        )
        self.assertAccepted(query, variables={"n": 5})
        self.assertRefused(query, "too complex", variables={"n": 100})
        self.assertRefused(query, "too complex")

    def test_unpaged_top_level_connection_counts_as_a_full_page(self):
        self.assertEqual(check_query_limits(parse("{ items { edges { node { id } } } }"), LIMITS), 301)

    def test_unpaged_nested_connection_counts_as_a_small_page(self):
        query = "{ items { edges { node { children { edges { node { id } } } } } } }"
        self.assertEqual(check_query_limits(parse(query), LIMITS), 3301)

    def test_nested_connection_with_explicit_page_size_pays_for_it(self):
        query = (
            "{ items { edges { node { children(first: 100) { edges { node {"
            " children(first: 100) { edges { node { id } } } } } } } } } }"
        )
        self.assertRefused(query, "too complex")

    def test_mobile_insuree_enquiry_passes(self):
        self.assertLess(check_query_limits(parse(MOBILE_INSUREE_ENQUIRY), LIMITS), 50000)

    def test_introspection_disabled(self):
        self.assertRefused("{ __schema { types { name } } }", "Introspection is disabled")
        self.assertRefused('{ __type(name: "Item") { name } }', "Introspection is disabled")
        self.assertAccepted("{ items(first: 1) { __typename } }")

    def test_introspection_enabled_allows_the_standard_introspection_query(self):
        limits = QueryLimits(**{**LIMITS.__dict__, "introspection": True})
        self.assertAccepted(get_introspection_query(descriptions=True), limits=limits)

    def test_circular_introspection_is_bounded_by_depth(self):
        limits = QueryLimits(**{**LIMITS.__dict__, "introspection": True})
        query = "{ __schema { types { " + "fields { type { fields { type { " * 5 + "name" + " } } } }" * 5 + " } } }"
        self.assertRefused(query, "too deep", limits=limits)

    def test_zero_disables_a_limit(self):
        limits = QueryLimits(**{**LIMITS.__dict__, "max_depth": 0})
        self.assertAccepted("{ " + _nested_parents(24) + " }", limits=limits)

    def test_error_code(self):
        errors = validate(
            SCHEMA, parse("{ " + _nested_parents(24) + " }"), validation_rules(None, LIMITS)
        )
        self.assertEqual(errors[0].extensions["code"], "QUERY_LIMIT_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
