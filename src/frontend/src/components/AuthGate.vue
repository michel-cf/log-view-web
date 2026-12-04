<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";

import App from "../App.vue";
import { authRequest } from "../auth.js";

const username = ref(null);
const loginName = ref("");
const password = ref("");
const ready = ref(false);
const busy = ref(false);
const error = ref("");

async function refresh() {
  ready.value = false;
  try {
    username.value = (await authRequest()).username;
    ready.value = true;
  } catch (failure) {
    error.value = failure.message;
  }
}

async function login() {
  busy.value = true;
  error.value = "";
  try {
    username.value = (await authRequest("login", {
      username: loginName.value, password: password.value,
    })).username;
  } catch (failure) {
    error.value = failure.message;
  } finally {
    password.value = "";
    busy.value = false;
  }
}

async function logout() {
  busy.value = true;
  error.value = "";
  try {
    await authRequest("logout");
    username.value = null;
    await refresh();
  } catch (failure) {
    error.value = failure.message;
  } finally {
    busy.value = false;
  }
}

function expired() {
  if (username.value === null) return;
  username.value = null;
  error.value = "Your session has ended. Please sign in again.";
  refresh();
}

onMounted(() => {
  window.addEventListener("authentication-expired", expired);
  refresh();
});
onBeforeUnmount(() => window.removeEventListener("authentication-expired", expired));
</script>

<template>
  <template v-if="username">
    <div class="auth-bar">
      <span>Signed in as {{ username }}</span>
      <button type="button" :disabled="busy" @click="logout">Sign out</button>
      <p v-if="error" class="message message--error" role="alert">{{ error }}</p>
    </div>
    <App />
  </template>
  <main v-else class="auth-login">
    <h1>Log View Web</h1>
    <h2>Sign in</h2>
    <p v-if="error" class="message message--error" role="alert">{{ error }}</p>
    <form v-if="ready" @submit.prevent="login">
      <label for="login-username">Username</label>
      <input id="login-username" v-model="loginName" autocomplete="username" maxlength="150" required>
      <label for="login-password">Password</label>
      <input id="login-password" v-model="password" type="password" autocomplete="current-password" maxlength="4096" required>
      <button type="submit" :disabled="busy">{{ busy ? "Signing in..." : "Sign in" }}</button>
    </form>
    <button v-else-if="error" type="button" @click="refresh">Retry authentication</button>
    <p v-else role="status">Checking session...</p>
  </main>
</template>

<style scoped>
.auth-bar { display: flex; align-items: center; gap: 1rem; padding: 0.5rem 1.5rem; }
.auth-login { max-width: 28rem; margin: 4rem auto; padding: 1.5rem; }
form { display: grid; gap: 0.75rem; }
</style>
