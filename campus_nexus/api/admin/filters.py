from rest_framework.filters import OrderingFilter, SearchFilter


class AdminSearchFilter(SearchFilter):
    """Use only the first terms, since each one adds a condition per search field to the query."""

    max_terms = 20

    def get_search_terms(self, request):
        return list(super().get_search_terms(request))[: self.max_terms]


class AdminOrderingFilter(OrderingFilter):
    """Append a primary-key tie-break so pages never repeat or skip rows."""

    def get_ordering(self, request, queryset, view):
        ordering = tuple(super().get_ordering(request, queryset, view) or queryset.query.order_by)
        if any(term in ("pk", "-pk", "id", "-id") for term in ordering):
            return ordering
        return (*ordering, "-pk")
