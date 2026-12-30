#pragma once
/* Reserved Stage 3 mic capture interface; not implemented in Stage 2. */
#include <stddef.h>
#include <stdint.h>
typedef struct audio_in_handle *audio_in_handle_t;
int audio_in_reserve_only(void);
