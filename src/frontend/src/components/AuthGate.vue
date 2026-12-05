<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";

import App from "../App.vue";
import { authRequest, getAuthProviders } from "../auth.js";

const username = ref(null);
const anonymous = ref(false);
const loginName = ref("");
const password = ref("");
const ready = ref(false);
const busy = ref(false);
const error = ref("");
const providers = ref({ password_auth: true, sso_providers: [] });

async function refresh() {
  ready.value = false;
  try {
    const session = await authRequest();
    username.value = session.username;
    anonymous.value = Boolean(session.anonymous);
    if (!username.value) {
      providers.value = await getAuthProviders();
    }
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
    <div v-if="!anonymous" class="auth-bar">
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
    <template v-if="ready">
      <div v-if="providers.sso_providers && providers.sso_providers.length" class="sso-providers">
        <a
          v-for="sso in providers.sso_providers"
          :key="sso.id"
          :href="sso.auth_url"
          class="sso-button"
        >
          Sign in with {{ sso.name }}
        </a>
      </div>
      <div v-if="providers.sso_providers && providers.sso_providers.length && providers.password_auth" class="auth-divider">
        <span>or</span>
      </div>
      <form v-if="providers.password_auth" @submit.prevent="login">
        <label for="login-username">Username</label>
        <input id="login-username" v-model="loginName" autocomplete="username" maxlength="150" required>
        <label for="login-password">Password</label>
        <input id="login-password" v-model="password" type="password" autocomplete="current-password" maxlength="4096" required>
        <button type="submit" :disabled="busy">{{ busy ? "Signing in..." : "Sign in" }}</button>
      </form>
    </template>
    <button v-else-if="error" type="button" @click="refresh">Retry authentication</button>
    <p v-else role="status">Checking session...</p>
  </main>
</template>

<style scoped>
.auth-bar { display: flex; align-items: center; gap: 1rem; padding: 0.5rem 1.5rem; }
.auth-login { max-width: 28rem; margin: 4rem auto; padding: 1.5rem; }
form { display: grid; gap: 0.75rem; }
.sso-providers { display: grid; gap: 0.75rem; margin-bottom: 0.75rem; }
.sso-button {
  display: block;
  text-align: center;
  padding: 0.6rem 1rem;
  background-color: #0066cc;
  color: #fff;
  text-decoration: none;
  border-radius: 4px;
  font-weight: 500;
}
.sso-button:hover {
  background-color: #0052a3;
}
.auth-divider {
  display: flex;
  align-items: center;
  text-align: center;
  margin: 1rem 0;
}
.auth-divider::before,
.auth-divider::after {
  content: '';
  flex: 1;
  border-bottom: 1px solid #ccc;
}
.auth-divider span {
  padding: 0 0.5rem;
  color: #666;
  font-size: 0.875rem;
}
</style>
