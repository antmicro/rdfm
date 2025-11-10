<template>
    <p>Logging in</p>
</template>

<script lang="ts">
import {
    LOGIN_PATH,
    OIDC_TOKEN_URL,
    FRONTEND_URL,
    OAUTH2_CLIENT,
    OAUTH2_CLIENT_SECRET,
} from '@/common/utils';
import { useRoute, useRouter } from 'vue-router';

export default {
    setup() {
        return {
            route: useRoute(),
            router: useRouter(),
        };
    },
    mounted() {
        // Authenticate user with Authorization Code Grant
        const urlParams = new URLSearchParams(window.location.search);
        const code = urlParams.get('code');

        if (!code) {
            console.error('No authorization code found. Make sure you are logged in.');
            window.location.href = LOGIN_PATH;
            return;
        }

        // Token request
        const params = new URLSearchParams({
            code: code!,
            grant_type: 'authorization_code',
            response_type: 'token',
            client_id: OAUTH2_CLIENT,
            client_secret: OAUTH2_CLIENT_SECRET,
            redirect_uri: FRONTEND_URL + '/auth_data',
        });

        fetch(OIDC_TOKEN_URL, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: params.toString(),
        }).then((response) => {
            if (!response.ok) {
                console.error('Could not obtain access token. Make sure you are logged in.');
                window.location.href = LOGIN_PATH;
                return;
            }
            response.json().then((tokens) => {
                localStorage.setItem('access_token', tokens.access_token);
                localStorage.setItem('refresh_token', tokens.refresh_token);
                localStorage.setItem('expires_in', tokens.expires_in);
                this.router.push('/');
            });
        });
    },
};
</script>
