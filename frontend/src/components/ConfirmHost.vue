<script setup lang="ts">
import { ref, watch } from 'vue'
import { settleConfirm, useConfirmState } from '../composables/confirm'

const state = useConfirmState()
const cancelButton = ref<HTMLButtonElement>()
watch(cancelButton, (button) => button?.focus(), { flush: 'post' })
</script>

<template>
  <Teleport to="body">
    <div
      v-if="state.visible"
      class="modal-overlay modal-overlay-center confirm-overlay"
      @keydown.esc.stop="settleConfirm(false)"
      @mousedown.self="settleConfirm(false)"
    >
      <div class="modal-card confirm-card" role="alertdialog" aria-modal="true">
        <h3 class="confirm-title">{{ state.title }}</h3>
        <p class="confirm-message">{{ state.message }}</p>
        <div class="confirm-actions">
          <button ref="cancelButton" class="btn" @click="settleConfirm(false)">{{ state.cancelText }}</button>
          <button
            class="btn"
            :class="state.danger ? 'btn-danger' : 'btn-primary'"
            @click="settleConfirm(true)"
          >
            {{ state.confirmText }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
