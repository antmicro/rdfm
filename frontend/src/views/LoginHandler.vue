<template>
    <p>Logging in</p>
</template>

<script lang="ts">
import {
    getLoginPath,
    getCodeVerifier,
    clearCodeVerifier,
    OIDC_TOKEN_URL,
    FRONTEND_URL,
    OAUTH2_CLIENT,
} from '@/common/utils';
import { useRoute, useRouter } from 'vue-router';

export default {
    setup() {
        return {
            route: useRoute(),
            router: useRouter(),
        };
    },
    async mounted() {
        const urlParams = new URLSearchParams(window.location.search);
        const code = urlParams.get('code');

        if (!code) {
            console.error('No authorization code found. Make sure you are logged in.');
            window.location.href = await getLoginPath();
            return;
        }

        const codeVerifier = getCodeVerifier();
        if (!codeVerifier) {
            console.error('No PKCE code verifier found. Make sure you are logged in.');
            window.location.href = await getLoginPath();
            return;
        }

        // Token request
        const params = new URLSearchParams({
            code: code!,
            grant_type: 'authorization_code',
            response_type: 'token',
            client_id: OAUTH2_CLIENT,
            redirect_uri: FRONTEND_URL + '/auth_data',
            code_verifier: codeVerifier,
        });

        fetch(OIDC_TOKEN_URL, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: params.toString(),
        }).then(async (response) => {
            if (!response.ok) {
                console.error('Could not obtain access token. Make sure you are logged in.');
                window.location.href = await getLoginPath();
                return;
            }
            response.json().then((tokens) => {
                clearCodeVerifier();
                localStorage.setItem('access_token', tokens.access_token);
                localStorage.setItem('refresh_token', tokens.refresh_token);
                localStorage.setItem('expires_in', tokens.expires_in);
                this.router.push('/');
            });
        });
    },
};
</script>
