# Workflow

The environment variable `DEPS_IMAGE` contains the Docker image with all dependencies pre-installed.
**All project code and tests MUST run inside this container:**

```bash
docker run --rm -v "$(pwd):/repo" -w /repo "$DEPS_IMAGE" python3 -m pytest tests/test_datastructures.py::TestHeaders::test_basic_interface tests/test_datastructures.py::TestHeaders::test_set_arguments tests/test_http.py::TestHTTPUtility::test_accept_parameter_with_space tests/test_http.py::TestHTTPUtility::test_dump_options_header tests/test_send_file.py::test_disposition_name[False-inline] tests/test_send_file.py::test_disposition_name[True-attachment] tests/test_send_file.py::test_object_attachment_requires_name tests/test_wrappers.py::test_common_response_descriptors -xvs
```

Do NOT `pip install` on the host — the container already has everything.
Make sure all tests passed after making changes.
