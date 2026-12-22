# API reference

Everything below is exported from `django_service_specs` directly, and from the
subpackage it is listed under. Import from the package root in application
code; the subpackage paths are where each name is defined.

The pydantic adapters are the one exception. pydantic is an optional extra,
so they are exported from `django_service_specs.adapters.pydantic` alone, and
importing the package root never imports pydantic.

## Settings

Two Django settings, each read at the call rather than at import, so
`override_settings` reaches a spec built before it. The management command's
output format is `SPEC_CLI_OUTPUT`, read by
[django-spec-cli](https://artui.github.io/django-spec-cli/).

- **`SERVICE_SPECS_MAX_ARRAY_LENGTH`**: the most elements an array argument
  takes where its parameter declares no `max_length`, and the most rows a
  `many` call carries where its spec declares no `many_max_length`. `1000`
  when unset; `None` bounds no array. Anything but a non-negative `int` or
  `None` is refused as `ImproperlyConfigured` where it is read. See
  [how long a list may be](arguments.md#how-long-a-list-may-be).
  [`flat_arguments`][django_service_specs.flat.flat_arguments.flat_arguments]
  bounds a query string's lists by the same key.
- **`SERVICE_SPECS_FIELD_SCHEMA_REGISTRY`**: the dotted path to a
  [`JsonSchemaRegistry`][django_service_specs.types.json_schema_registry.JsonSchemaRegistry],
  the project's field schema rules, read beside a seat's own, the most specific
  class winning. Unset, there are none. A value that is no string, a path that does not
  import, or one naming anything but a registry is refused as
  `ImproperlyConfigured` where it is read. See
  [field schema rules](schema.md#field-schema-rules).
- **`SERVICE_SPECS_IMPERSONATION_POLICY`**: the dotted path to a sync function
  handed `(actor, subject)`, true when the first may be logged in as the second.
  Unset, nobody may. It is asked on every call an
  [`Impersonating`][django_service_specs.types.impersonating.Impersonating]
  makes. A value that is no string, a path that does not import, or one naming a
  class, an `async def` or anything else that cannot be called is refused as
  `ImproperlyConfigured` where it is read. See
  [logged in as someone](dispatching.md#logged-in-as-someone).

## Specs

::: django_service_specs.specs.service_spec.ServiceSpec
::: django_service_specs.specs.selector_spec.SelectorSpec
::: django_service_specs.specs.context_arguments.ContextArguments
::: django_service_specs.specs.spec_source.SpecSource
::: django_service_specs.specs.kernel_spec.kernel_spec
::: django_service_specs.specs.spec_description.spec_description
::: django_service_specs.specs.untyped_provider_warning.UntypedProviderWarning
::: django_service_specs.specs.untyped_provider_overwrite_warning.UntypedProviderOverwriteWarning

## Parameters

::: django_service_specs.parameters.parameters.Parameter
::: django_service_specs.parameters.parameters.Parameters
::: django_service_specs.parameters.check_arguments.check_arguments
::: django_service_specs.parameters.non_field_errors.NON_FIELD_ERRORS
::: django_service_specs.parameters.non_field_keys.NON_FIELD_KEYS
::: django_service_specs.parameters.coerce_flat.coerce_flat
::: django_service_specs.parameters.invalid_arguments.InvalidArguments
::: django_service_specs.parameters.coded_message.CodedMessage
::: django_service_specs.parameters.refusal_messages.refusal_messages
::: django_service_specs.parameters.expected_type_refusal.expected_type_refusal
::: django_service_specs.parameters.max_length_in_force.max_length_in_force
::: django_service_specs.parameters.clean_held_to_their_columns.clean_held_to_their_columns
::: django_service_specs.parameters.string_lengths.string_lengths
::: django_service_specs.parameters.constraints_not_held.constraints_not_held

## Flat sources

::: django_service_specs.flat.flat_arguments.flat_arguments

## Validation

::: django_service_specs.validation.validator.Validator
::: django_service_specs.validation.validated.Validated
::: django_service_specs.validation.validator_parameters.validator_parameters

::: django_service_specs.validation.validation_context.ValidationContext

## Output

::: django_service_specs.output.presenter.Presenter
::: django_service_specs.output.presentation_context.PresentationContext
::: django_service_specs.output.output.Output
::: django_service_specs.output.output.OutputField
::: django_service_specs.output.field_marking.FieldMarking
::: django_service_specs.output.audience_projection.AudienceProjection
::: django_service_specs.dispatch.audience_projection_for_spec.audience_projection_for_spec
::: django_service_specs.dispatch.output_field_roles.output_field_roles
::: django_service_specs.output.project_payload.project_payload
::: django_service_specs.output.spoken_choices.spoken_choices
::: django_service_specs.output.annotate_output_schema.annotate_output_schema
::: django_service_specs.output.raw_values_schema.raw_values_schema
::: django_service_specs.output.split_raw_values.split_raw_values

## Files

A spec whose result is a file, as [presenting a file](files.md) describes it.

::: django_service_specs.types.file_result.FileResult
::: django_service_specs.types.file_too_large.FileTooLarge
::: django_service_specs.output.file_presenter.FilePresenter
::: django_service_specs.schema.file_output.file_output

## JSON Schema

::: django_service_specs.schema.spec_input_schema.spec_input_schema
::: django_service_specs.schema.spec_caller_input_schema.spec_caller_input_schema
::: django_service_specs.schema.spec_output_schema.spec_output_schema
::: django_service_specs.schema.spec_schema_fragment.spec_schema_fragment
::: django_service_specs.schema.with_schema_fragment.with_schema_fragment
::: django_service_specs.schema.parameters_schema.parameters_schema
::: django_service_specs.schema.output_schema.output_schema
::: django_service_specs.schema.can_present_nothing.can_present_nothing
::: django_service_specs.types.json_schema_registry.JsonSchemaRegistry
::: django_service_specs.schema.registered_fragment.registered_fragment
::: django_service_specs.schema.fragment_keywords.fragment_keywords

## Dataclass adapters

::: django_service_specs.adapters.dataclass.dataclass_validator.DataclassValidator
::: django_service_specs.adapters.dataclass.dataclass_presenter.DataclassPresenter

## Forms adapter

::: django_service_specs.adapters.forms.form_validator.FormValidator
::: django_service_specs.adapters.forms.form_keywords.form_keywords

## Filters adapter

::: django_service_specs.adapters.filters.filter_set_parameters.filter_set_parameters

## Pydantic adapters

Installed with the `pydantic` extra and imported from
`django_service_specs.adapters.pydantic`.

::: django_service_specs.adapters.pydantic.pydantic_validator.PydanticValidator
::: django_service_specs.adapters.pydantic.pydantic_presenter.PydanticPresenter

## Dispatch

::: django_service_specs.dispatch.dispatch.dispatch
::: django_service_specs.dispatch.adispatch.adispatch
::: django_service_specs.dispatch.dispatch_result.DispatchResult
::: django_service_specs.dispatch.present.present
::: django_service_specs.dispatch.apresent.apresent
::: django_service_specs.dispatch.present_for_audience.present_for_audience
::: django_service_specs.dispatch.resolve_target.resolve_target
::: django_service_specs.dispatch.resolved_target.ResolvedTarget
::: django_service_specs.dispatch.resolve_seeds.resolve_seeds
::: django_service_specs.dispatch.paginate_output.paginate_output
::: django_service_specs.dispatch.paginate_output.DEFAULT_PAGE_SIZE
::: django_service_specs.dispatch.bind_arguments.bind_arguments
::: django_service_specs.dispatch.check_requested_input.check_requested_input
::: django_service_specs.dispatch.check_call.check_call
::: django_service_specs.dispatch.checked_call.CheckedCall
::: django_service_specs.dispatch.check_seeds.check_seeds
::: django_service_specs.dispatch.seed_named_parameters.seed_named_parameters
::: django_service_specs.dispatch.provider_reached.provider_reached
::: django_service_specs.dispatch.unreceived_fields.unreceived_fields
::: django_service_specs.dispatch.check_server_arguments.check_server_arguments
::: django_service_specs.dispatch.apply_server_arguments.apply_server_arguments
::: django_service_specs.dispatch.refusals.REFUSALS
::: django_service_specs.dispatch.unanswered_refusals.unanswered_refusals
::: django_service_specs.dispatch.relax_partial.relax_partial

## Affordances

::: django_service_specs.affordances.enforce_affordances.enforce_affordances
::: django_service_specs.affordances.unmet_operation_affordance.unmet_operation_affordance
::: django_service_specs.affordances.operation_affordances.operation_affordances
::: django_service_specs.affordances.aenforce_affordances.aenforce_affordances
::: django_service_specs.affordances.aunmet_operation_affordance.aunmet_operation_affordance
::: django_service_specs.affordances.row_affordance_answers.row_affordance_answers
::: django_service_specs.affordances.affordances_key.AFFORDANCES_KEY
::: django_service_specs.links.row_links.row_links
::: django_service_specs.links.link_bindings.link_bindings
::: django_service_specs.links.check_links.check_links

## Authorization

::: django_service_specs.authorization.permission_check.PermissionCheck
::: django_service_specs.specs.check_permissions.check_permissions
::: django_service_specs.authorization.unrestricted.Unrestricted
::: django_service_specs.authorization.all_of.AllOf
::: django_service_specs.authorization.any_of.AnyOf
::: django_service_specs.authorization.none_of.NoneOf
::: django_service_specs.authorization.acting_for.ActingFor
::: django_service_specs.types.impersonating.Impersonating
::: django_service_specs.dispatch.grant.Grant
::: django_service_specs.dispatch.call_seeds.CallSeeds
::: django_service_specs.dispatch.authorize.authorize
::: django_service_specs.dispatch.authorize_scope.authorize_scope
::: django_service_specs.dispatch.checks_read_arguments.checks_read_arguments
::: django_service_specs.dispatch.authorize_without_arguments.authorize_without_arguments
::: django_service_specs.dispatch.authorize_target.authorize_target
::: django_service_specs.authorization.resolve_principal.resolve_principal
::: django_service_specs.authorization.principal_resolvers.PrincipalResolvers
::: django_service_specs.authorization.principal_resolvers.DEFAULT_PRINCIPAL_RESOLVERS
::: django_service_specs.authorization.resolve_acting_for.resolve_acting_for
::: django_service_specs.authorization.resolve_impersonating.resolve_impersonating
::: django_service_specs.authorization.is_deactivated.is_deactivated
::: django_service_specs.authorization.sync_answer.sync_answer
::: django_service_specs.authorization.not_permitted.NotPermitted
::: django_service_specs.authorization.permission_check_denied.PermissionCheckDenied
::: django_service_specs.types.denial_stage.DenialStage
::: django_service_specs.authorization.principal_unavailable.PrincipalUnavailable

## Services

::: django_service_specs.services.run_service.run_service
::: django_service_specs.services.arun_service.arun_service
::: django_service_specs.services.service_error.ServiceError
::: django_service_specs.services.service_validation_error.ServiceValidationError
::: django_service_specs.services.service_conflict.ServiceConflict
::: django_service_specs.services.service_not_found.ServiceNotFound
::: django_service_specs.services.context_row_not_found.ContextRowNotFound
::: django_service_specs.services.action_unavailable.ActionUnavailable
::: django_service_specs.services.additional_input_required.AdditionalInputRequired
::: django_service_specs.services.create_service.CreateService
::: django_service_specs.services.update_service.UpdateService
::: django_service_specs.services.delete_service.DeleteService
::: django_service_specs.services.implements.implements

## Pool

::: django_service_specs.pool.pool_seeds.PoolSeeds
::: django_service_specs.pool.pool_seeds.DEFAULT_POOL_SEEDS
::: django_service_specs.pool.reserved_pool_seeds.RESERVED_POOL_SEEDS
::: django_service_specs.pool.call_seeds.CALL_SEEDS
::: django_service_specs.pool.base_pool.base_pool
::: django_service_specs.pool.seeded_pool.seeded_pool
::: django_service_specs.pool.null_progress.null_progress
::: django_service_specs.pool.combine_progress.combine_progress
::: django_service_specs.pool.provider_keys.provider_keys
::: django_service_specs.specs.server_owned_keys.server_owned_keys
::: django_service_specs.specs.route_captures.route_captures

::: django_service_specs.pool.resolve_callable_kwargs.resolve_callable_kwargs

## Argument sources

::: django_service_specs.sources.merge_sources.merge_sources
::: django_service_specs.sources.check_sources.check_sources
::: django_service_specs.parameters.conflicting_arguments.ConflictingArguments
::: django_service_specs.sources.source_case.SourceCase
::: django_service_specs.sources.source_cases.SOURCE_CASES

## Mutations

::: django_service_specs.mutations.create_from_input.create_from_input
::: django_service_specs.mutations.acreate_from_input.acreate_from_input
::: django_service_specs.mutations.update_from_input.update_from_input
::: django_service_specs.mutations.aupdate_from_input.aupdate_from_input
::: django_service_specs.mutations.apply_input.apply_input
::: django_service_specs.mutations.delete_relations.delete_relations
::: django_service_specs.mutations.adelete_relations.adelete_relations
::: django_service_specs.mutations.register_row_error.register_row_error
::: django_service_specs.mutations.change_result.ChangeResult
::: django_service_specs.mutations.field_change.FieldChange
::: django_service_specs.mutations.child_collection_change.ChildCollectionChange
::: django_service_specs.mutations.related_object_change.RelatedObjectChange
::: django_service_specs.mutations.create_model.create_model
::: django_service_specs.mutations.acreate_model.acreate_model
::: django_service_specs.mutations.update_model.update_model
::: django_service_specs.mutations.aupdate_model.aupdate_model
::: django_service_specs.mutations.delete_model.delete_model
::: django_service_specs.mutations.adelete_model.adelete_model
::: django_service_specs.mutations.delete_collection.delete_collection
::: django_service_specs.mutations.adelete_collection.adelete_collection

## Relations

::: django_service_specs.relations.relation_spec.RelationSpec
::: django_service_specs.relations.child_spec.ChildSpec
::: django_service_specs.relations.forward_relation_spec.ForwardRelationSpec
::: django_service_specs.relations.reverse_one_to_one_spec.ReverseOneToOneSpec
::: django_service_specs.relations.many_to_many_spec.ManyToManySpec
::: django_service_specs.relations.generic_relation_spec.GenericRelationSpec

## Registry

::: django_service_specs.registry.spec_registry.SpecRegistry
::: django_service_specs.registry.registered_spec.RegisteredSpec
::: django_service_specs.registry.unguarded_specs.unguarded_specs
::: django_service_specs.registry.unguarded_spec.UnguardedSpec

## Selectors

::: django_service_specs.selectors.shape_queryset.shape_queryset
::: django_service_specs.selectors.run_selector.run_selector
::: django_service_specs.selectors.arun_selector.arun_selector
::: django_service_specs.selectors.materialize_retrieve.materialize_retrieve
::: django_service_specs.selectors.amaterialize_retrieve.amaterialize_retrieve
::: django_service_specs.selectors.is_queryset.is_queryset
::: django_service_specs.selectors.selector.Selector
::: django_service_specs.selectors.async_selector.AsyncSelector
::: django_service_specs.selectors.list_selector.ListSelector
::: django_service_specs.selectors.retrieve_selector.RetrieveSelector

## Types

::: django_service_specs.types.dispatch_error.DispatchError
::: django_service_specs.types.unset.UNSET
::: django_service_specs.types.unset.UnsetType
::: django_service_specs.types.is_supplied.is_supplied
::: django_service_specs.types.supplied_fields.supplied_fields
::: django_service_specs.types.transport_key.TRANSPORT_KEY
::: django_service_specs.types.paging_arguments.PAGING_ARGUMENTS
::: django_service_specs.types.raw_values_argument.RAW_VALUES_ARGUMENT
::: django_service_specs.types.portable_name.PORTABLE_NAME
::: django_service_specs.types.call_transport.call_transport
::: django_service_specs.types.build_call_context.build_call_context
::: django_service_specs.types.affordance.Affordance
::: django_service_specs.types.spec_link.SpecLink
::: django_service_specs.types.progress_reporter.ProgressReporter
::: django_service_specs.types.provider_keys.ProviderKeys
::: django_service_specs.types.server_arguments.ServerArguments
::: django_service_specs.types.output_page.OutputPage
::: django_service_specs.types.value_formatter.ValueFormatter
::: django_service_specs.types.no_input.NoInput
::: django_service_specs.types.unguarded_reason.UnguardedReason
::: django_service_specs.types.refusal_finding.RefusalFinding
::: django_service_specs.types.refusal_finding_kind.RefusalFindingKind
::: django_service_specs.types.selector_kind.SelectorKind
::: django_service_specs.types.field_audience.FieldAudience
::: django_service_specs.types.unknown_arguments.UnknownArguments
::: django_service_specs.types.relation_mode.RelationMode
::: django_service_specs.types.relation_orphan.RelationOrphan
::: django_service_specs.types.relation_phase.RelationPhase
::: django_service_specs.types.relation_outcome.RelationOutcome
::: django_service_specs.types.is_async.is_async
