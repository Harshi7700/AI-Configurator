
from summary_helper import get_ppc_summary

# Mock selections for a full configuration
mock_selections = {
    "process_connections": "010",
    "case_options": "N",
    "electronics_interface": "D",
    "approvals": "G",
    "calibration_options3": "G",
    "measurement_application_software": "A",
    "language": "E",
    "conduit_connections": "B",
    "eto_number": "99999"
}

print("Running mock summary for CMF100M with MANY selections:")
matches = get_ppc_summary("CMF100M", mock_selections)
print(f"Final matches: {len(matches)}")
if matches:
    print(f"Sample Matched Part: {matches[0].get('select_part')} - {matches[0].get('part_description')}")
