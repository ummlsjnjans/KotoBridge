// The translation symbols come from the voxnexus-mt static library; this only adds a GPU check.
#include "ggml-backend.h"

#ifdef _WIN32
#define KOTOVOX_API __declspec(dllexport)
#else
#define KOTOVOX_API __attribute__((visibility("default")))
#endif

extern "C" KOTOVOX_API int kotovox_gpu_count(void) {
    int count = 0;
    for (size_t i = 0; i < ggml_backend_dev_count(); ++i) {
        const auto type = ggml_backend_dev_type(ggml_backend_dev_get(i));
        if (type == GGML_BACKEND_DEVICE_TYPE_GPU || type == GGML_BACKEND_DEVICE_TYPE_IGPU) {
            ++count;
        }
    }
    return count;
}
