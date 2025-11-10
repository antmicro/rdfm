<!--
Copyright (c) 2024-2025 Antmicro <www.antmicro.com>

SPDX-License-Identifier: Apache-2.0
-->

<template>
    <div
        v-if="loggedIn"
        id="main"
        @click="
            (e: MouseEvent) =>
                (accMenuOpen = ($refs.menu as HTMLElement).contains(e.target as HTMLElement))
        "
    >
        <div id="logobar">
            <Logo id="logo" />

            <div id="settings">
                <div style="position: relative" ref="menu">
                    <img
                        src="../../public/assets/person.png"
                        @click="() => (accMenuOpen = true)"
                        style="cursor: pointer; height: 40px; border-radius: 50%"
                    />

                    <div :style="{ display: accMenuOpen ? 'grid' : 'none' }" class="menu">
                        <div class="menu-section-header">Account</div>
                        <div class="menu-row username">
                            <span>username:</span>
                            <span style="text-align: end">{{ userName }}</span>
                        </div>
                        <a :href="LOGOUT_PATH" class="menu-row">
                            Logout
                            <LogoutIcon style="float: right" />
                        </a>
                        <div class="menu-section-header">Roles</div>
                        <div
                            v-for="role in userRoles"
                            :key="role"
                            class="tag"
                            :style="{ border: '1px solid' + role.colour, color: role.colour }"
                        >
                            {{ role.name }}
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Navbar for navigation between views -->
        <div id="navbar">
            <div
                v-for="tab in SECTIONS"
                class="navbar-item"
                :class="{ active: tab.startsWith(route.name!.toString()) }"
                @click="router.push('/' + tab)"
            >
                {{ tab }}
            </div>
        </div>

        <DevicesList :tag="tag" v-if="tag !== undefined" />
        <DevicesList v-if="route.name === ActiveTab.Devices" />
        <PackagesList v-if="route.name === ActiveTab.Packages" />
        <GroupsList v-if="route.name === ActiveTab.Groups" />
        <Device v-if="route.name === ActiveTab.Device" />
    </div>
</template>

<style scoped>
@keyframes animate-fade {
    0% {
        max-height: 0px;
    }
    100% {
        max-height: 700px;
    }
}

#main {
    background-color: var(--background-100);
    min-height: 100vh;

    .menu {
        position: absolute;
        right: 0px;
        top: 50px;
        z-index: 1;

        background-color: var(--background-200);
        border: 1px solid var(--gray-400);
        border-radius: 10px;
        grid-template-rows: auto;
        grid-template-columns: auto;
        width: fit-content;
        min-width: 260px;

        overflow: hidden;

        animation-duration: 0.5s;
        animation-name: animate-fade;

        .menu-row.username {
            display: grid;
            grid-template-columns: auto auto;
            gap: 10px;
            text-wrap: nowrap;
        }

        .menu-row {
            padding: 10px;
            display: block;
        }

        .tag {
            display: block;
            padding: 0px;
            padding-left: 10px;
            padding-right: 10px;
            margin: 5px;
            margin-left: 10px;
            text-align: center;
            line-height: 2em;
            filter: brightness(130%);
            border-radius: 20px;
        }

        a.menu-row {
            cursor: pointer;
            text-decoration: none;
            color: white;
            &:hover {
                background-color: var(--gray-200);
            }
        }

        .menu-section-header {
            background-color: var(--gray-100);
            padding: 10px;
        }
    }

    & > #navbar {
        display: flex;
        justify-content: left;
        gap: 0.5em;
        background-color: var(--background-200);
        padding: 0 1.8em;

        > .navbar-item {
            color: var(--gray-800);
            cursor: pointer;
            padding: 0.5em;
            font-size: larger;
            text-transform: capitalize;

            &.active {
                color: var(--gray-1000);
                border-bottom: 1px solid var(--gray-1000);
            }

            &:hover {
                color: var(--gray-900);
                border-bottom: 1px solid var(--gray-900);
            }
        }
    }
    & > #logobar {
        color: white;
        padding: 2em;
        padding-bottom: 0em;
        background-color: var(--background-200);

        display: flex;
        justify-content: space-between;
        align-items: center;

        & > #logo {
            height: 4em;
            width: 10em;
        }

        & > #settings {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 2em;
        }
    }
}
</style>

<script lang="ts">
import { ref, computed, type PropType } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
    fetchWrapper,
    LOGIN_PATH,
    LOGOUT_PATH,
    OAUTH2_CLIENT,
    OAUTH2_CLIENT_SECRET,
    OIDC_TOKEN_URL,
    permissions,
    PERMISSIONS_ENDPOINT,
    adminRoles,
    type Permission,
    useNotifications,
    POLL_INTERVAL,
} from '../common/utils';

import DevicesList from '../components/devices/DevicesList.vue';
import PackagesList from '../components/packages/PackagesList.vue';
import GroupsList from '../components/groups/GroupsList.vue';
import Logo from '../images/Logo.vue';
import LogoutIcon from '@/images/LogoutIcon.vue';
import Device from '@/components/devices/Device.vue';
import {
    deviceUpdates,
    deviceVersions,
    registeredDevicesResources,
    updatesInProgressResources,
} from '../components/devices/devices';

export enum ActiveTab {
    Device = 'device',
    Devices = 'devices',
    Packages = 'packages',
    Groups = 'groups',
}

export const SECTIONS = [ActiveTab.Devices, ActiveTab.Packages, ActiveTab.Groups];
const notif = useNotifications();

export default {
    props: {
        activeTab: Object as PropType<ActiveTab>,
        tag: {
            type: String,
            required: false,
        },
    },
    components: {
        Logo,
        LogoutIcon,
        DevicesList,
        PackagesList,
        GroupsList,
        Device,
    },
    setup(props) {
        const router = useRouter();
        const route = useRoute();
        const loggedIn = ref(false);
        const accMenuOpen = ref(false);
        const intervalID = ref<number | null>(null);

        const parseJWT = (token: string) => {
            const binaryString = atob(token.split('.')[1]);
            return JSON.parse(binaryString);
        };

        const parsedToken = computed(() => {
            if (loggedIn.value) {
                const accessToken = localStorage.getItem('access_token');
                if (accessToken !== null) {
                    return parseJWT(accessToken);
                }
            }
            return undefined;
        });

        const userName = computed(() => {
            if (loggedIn.value && parsedToken.value !== undefined) {
                return parsedToken.value['preferred_username'];
            }
            return undefined;
        });

        const stringToColour = (str: string) => {
            let hash = 0;
            const a = 2;
            const b = 3;
            const c = 3;
            const max = 0xffffff;
            for (let i = 0; i < str.length; i++) {
                hash = (a * hash + str.charCodeAt(i) * b + c) % max;
            }

            return '#' + hash.toString(16).padStart(6, '0');
        };

        const userRoles = computed(() => {
            if (loggedIn.value && parsedToken.value !== undefined) {
                return parsedToken.value['realm_access']['roles']
                    .filter((role: string) => role.startsWith('rdfm'))
                    .sort()
                    .map((role: string) => ({ name: role, colour: stringToColour(role) }));
            }
            return undefined;
        });

        return {
            ...props,
            loggedIn,
            accMenuOpen,
            LOGIN_PATH,
            LOGOUT_PATH,
            OAUTH2_CLIENT,
            OAUTH2_CLIENT_SECRET,
            OIDC_TOKEN_URL,
            SECTIONS,
            userName,
            userRoles,
            ActiveTab,
            router,
            route,
            parsedToken,
            intervalID,
        };
    },
    watch: {
        userRoles(newValue) {
            adminRoles.value = newValue.map((role: { name: string }) => role.name);
            fetchWrapper(PERMISSIONS_ENDPOINT, 'GET').then(
                (response) =>
                    (permissions.value = response.data.filter(
                        (p: Permission) => p.user_id == this.parsedToken.sub,
                    )),
            );
        },
    },
    mounted() {
        if (localStorage.getItem('access_token') !== null) {
            this.loggedIn = true;
        } else {
            window.location.href = LOGIN_PATH;
        }

        // Refreshing access token
        const tokenLifespan = localStorage.getItem('expires_in');
        const timeout = tokenLifespan ? parseInt(tokenLifespan) * 1000 - 5000 : 60000;

        const refreshAccessToken = () => {
            if (localStorage.getItem('refresh_token') === null) {
                console.error('No refresh token found. Make sure you are logged in.');
                this.loggedIn = false;
                window.location.href = LOGIN_PATH;
                return;
            }
            const tokenParams = new URLSearchParams({
                grant_type: 'refresh_token',
                refresh_token: localStorage.getItem('refresh_token')!,
                client_id: OAUTH2_CLIENT,
                client_secret: OAUTH2_CLIENT_SECRET,
            });

            fetch(OIDC_TOKEN_URL, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: tokenParams.toString(),
            }).then((response) => {
                if (!response.ok) {
                    console.error('Failed to refresh access token. Please log in again.');
                    this.loggedIn = false;
                    window.location.href = LOGIN_PATH;
                    return;
                }
                response.json().then((tokens) => {
                    localStorage.setItem('access_token', tokens.access_token);
                    localStorage.setItem('refresh_token', tokens.refresh_token);
                });
            });
            setTimeout(refreshAccessToken, timeout);
        };

        setTimeout(refreshAccessToken, timeout);

        // Initializing SSE connection
        const accessToken = localStorage.getItem('access_token');

        this.intervalID = setInterval(() => {
            updatesInProgressResources.fetchResources();
            const states = updatesInProgressResources.resources.value ?? [];
            for (const e of states) {
                if (!deviceUpdates.has(e.mac_address) && !deviceVersions.has(e.mac_address)) {
                    notif.notifySuccess({
                        headline: `Device ${e.mac_address}`,
                        msg: 'Device update started',
                    });
                    deviceVersions.set(e.mac_address, e.version);
                }
                deviceUpdates.set(e.mac_address, e.progress);
            }
            const macSet = new Set(states.map((e) => e.mac_address));
            for (const mac of deviceUpdates.keys()) {
                if (!macSet.has(mac)) {
                    notif.notifySuccess({
                        headline: `Device ${mac}`,
                        msg: 'Device update finished',
                    });
                    deviceUpdates.delete(mac);
                    deviceVersions.delete(mac);
                }
            }
        }, POLL_INTERVAL);
    },
    unmounted() {
        if (this.intervalID != null) {
            clearInterval(this.intervalID);
        }
    },
};
</script>
