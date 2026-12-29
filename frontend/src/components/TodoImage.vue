<script setup lang="ts">
import { ref, watch } from 'vue'
import { apiRequest, getErrorMessage } from '../api/client'
import { t } from '../i18n'

const props = defineProps<{ todoId?: number; image: number | string }>()
const src = ref('')
const error = ref('')
watch(() => [props.todoId, props.image] as const, async ([id, image], _, cleanup) => {
  let active = true
  let objectUrl: string | undefined
  cleanup(() => {
    active = false
    if (objectUrl) URL.revokeObjectURL(objectUrl)
  })
  src.value = error.value = ''
  try {
    if (typeof image === 'string') {
      src.value = image
      return
    }
    const blob = await apiRequest<Blob>(`/todos/${id}/images/${image}`, { responseType: 'blob' })
    if (!active) return
    objectUrl = URL.createObjectURL(blob)
    src.value = objectUrl
  } catch (e) {
    if (active) error.value = getErrorMessage(e)
  }
}, { immediate: true })
</script>

<template>
  <span v-if="error" class="field-error">{{ error }}</span>
  <img v-else-if="src" :src="src" :alt="t('history.image_ids')" @error="error = t('todo.imageError')" />
</template>

<style scoped>
img { display: block; max-width: 100%; border-radius: 8px; margin-block: 8px; }
</style>
