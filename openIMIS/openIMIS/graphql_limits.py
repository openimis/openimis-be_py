from dataclasses import dataclass

from graphql import GraphQLError
from graphql.language import (
    BREAK,
    DirectiveNode,
    FieldNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    InlineFragmentNode,
    IntValueNode,
    OperationDefinitionNode,
    Visitor,
    VariableNode,
    visit,
)
from graphql.validation import ValidationRule, specified_rules

INTROSPECTION_FIELDS = frozenset({"__schema", "__type"})
PAGE_ARGUMENTS = ("first", "last")


@dataclass(frozen=True)
class QueryLimits:
    max_depth: int = 15
    max_aliases: int = 30
    max_fields: int = 1000
    max_directives: int = 20
    max_complexity: int = 250000
    page_size: int = 100
    nested_page_size: int = 10
    introspection: bool = False

    @classmethod
    def from_settings(cls):
        from django.conf import settings

        default = cls()
        graphene = getattr(settings, "GRAPHENE", {}) or {}
        return cls(
            max_depth=getattr(settings, "GRAPHQL_MAX_QUERY_DEPTH", default.max_depth),
            max_aliases=getattr(settings, "GRAPHQL_MAX_QUERY_ALIASES", default.max_aliases),
            max_fields=getattr(settings, "GRAPHQL_MAX_QUERY_FIELDS", default.max_fields),
            max_directives=getattr(settings, "GRAPHQL_MAX_QUERY_DIRECTIVES", default.max_directives),
            max_complexity=getattr(settings, "GRAPHQL_MAX_QUERY_COMPLEXITY", default.max_complexity),
            page_size=graphene.get("RELAY_CONNECTION_MAX_LIMIT") or default.page_size,
            nested_page_size=getattr(
                settings, "GRAPHQL_NESTED_CONNECTION_SIZE", default.nested_page_size
            ),
            introspection=getattr(settings, "GRAPHQL_INTROSPECTION_ENABLED", default.introspection),
        )


class QueryLimitExceeded(Exception):
    def __init__(self, message, node=None):
        super().__init__(message)
        self.node = node


def _exceeds(value, limit):
    return bool(limit) and limit > 0 and value > limit


class _DirectiveCounter(Visitor):
    def __init__(self):
        super().__init__()
        self.count = 0

    def enter_directive(self, node: DirectiveNode, *_args):
        self.count += 1


class _QueryWalker:
    def __init__(self, limits, fragments, variables):
        self.limits = limits
        self.fragments = fragments
        self.variables = variables if isinstance(variables, dict) else {}
        self.selections = 0
        self.aliases = 0

    def operation_cost(self, operation):
        return self._selection_set(operation.selection_set, 0, frozenset(), False)

    def _count_selection(self, node):
        self.selections += 1
        if _exceeds(self.selections, self.limits.max_fields):
            raise QueryLimitExceeded(
                f"Query has too many fields (maximum {self.limits.max_fields}).", node
            )

    def _selection_set(self, selection_set, depth, fragment_path, in_connection):
        cost = 0
        for selection in selection_set.selections:
            if isinstance(selection, FieldNode):
                cost += self._field(selection, depth + 1, fragment_path, in_connection)
            elif isinstance(selection, InlineFragmentNode):
                cost += self._selection_set(
                    selection.selection_set, depth, fragment_path, in_connection
                )
            elif isinstance(selection, FragmentSpreadNode):
                name = selection.name.value
                fragment = self.fragments.get(name)
                if fragment is None or name in fragment_path:
                    continue
                self._count_selection(selection)
                cost += self._selection_set(
                    fragment.selection_set, depth, fragment_path | {name}, in_connection
                )
        return cost

    def _field(self, node, depth, fragment_path, in_connection):
        self._count_selection(node)
        limits = self.limits
        if not limits.introspection and node.name.value in INTROSPECTION_FIELDS:
            raise QueryLimitExceeded("Introspection is disabled.", node)
        if node.alias is not None:
            self.aliases += 1
            if _exceeds(self.aliases, limits.max_aliases):
                raise QueryLimitExceeded(
                    f"Query has too many aliases (maximum {limits.max_aliases}).", node
                )
        if _exceeds(depth, limits.max_depth):
            raise QueryLimitExceeded(
                f"Query is too deep (maximum depth {limits.max_depth}).", node
            )
        if node.selection_set is None:
            return 1
        multiplier, is_connection = self._multiplier(node, in_connection)
        children = self._selection_set(
            node.selection_set, depth, fragment_path, in_connection or is_connection
        )
        return 1 + multiplier * children

    def _multiplier(self, node, in_connection):
        page_size = self.limits.page_size
        for argument in node.arguments or ():
            if argument.name.value not in PAGE_ARGUMENTS:
                continue
            value = argument.value
            if isinstance(value, IntValueNode):
                requested = int(value.value)
            elif isinstance(value, VariableNode):
                requested = self.variables.get(value.name.value)
            else:
                requested = None
            if isinstance(requested, int) and not isinstance(requested, bool):
                return max(1, min(requested, page_size)), True
            return page_size, True
        if any(
            isinstance(child, FieldNode) and child.name.value == "edges"
            for child in node.selection_set.selections
        ):
            if in_connection:
                return max(1, min(self.limits.nested_page_size, page_size)), True
            return page_size, True
        return 1, False


def check_query_limits(document, limits, variables=None):
    counter = _DirectiveCounter()
    visit(document, counter)
    if _exceeds(counter.count, limits.max_directives):
        raise QueryLimitExceeded(
            f"Query has too many directives (maximum {limits.max_directives})."
        )

    fragments = {
        definition.name.value: definition
        for definition in document.definitions
        if isinstance(definition, FragmentDefinitionNode)
    }
    walker = _QueryWalker(limits, fragments, variables)
    complexity = 0
    for definition in document.definitions:
        if isinstance(definition, OperationDefinitionNode):
            complexity += walker.operation_cost(definition)
    if _exceeds(complexity, limits.max_complexity):
        raise QueryLimitExceeded(
            f"Query is too complex (cost {complexity}, maximum {limits.max_complexity})."
        )
    return complexity


def query_limits_rule(limits, variables=None):
    class QueryLimitsRule(ValidationRule):
        def enter_document(self, node, *_args):
            try:
                check_query_limits(node, limits, variables)
            except QueryLimitExceeded as e:
                self.report_error(
                    GraphQLError(str(e), e.node, extensions={"code": "QUERY_LIMIT_EXCEEDED"})
                )
            return BREAK

    return QueryLimitsRule


def validation_rules(variables=None, limits=None):
    limits = limits or QueryLimits.from_settings()
    return (*specified_rules, query_limits_rule(limits, variables))
