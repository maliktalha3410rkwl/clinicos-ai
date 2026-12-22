from app.routers.resource_factory import build_resource_router
router = build_resource_router('/facility', 'Facility & Staff', ['departments','specializations','doctors','nurses','rooms_wards','appointment_types','doctor_schedules','doctor_leaves','working_hours','branches'])
