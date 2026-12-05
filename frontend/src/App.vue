<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import MainLayout from './layouts/MainLayout.vue'

const route = useRoute()
const bare = computed(() => route.path === '/login')
</script>

<template>
  <MainLayout v-if="!bare">
    <router-view />
  </MainLayout>
  <router-view v-else />
</template>
