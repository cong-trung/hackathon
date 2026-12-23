import { apiSlice } from './apiSlice';

export const adminApi = apiSlice.injectEndpoints({
    endpoints: (builder) => ({
        getAdminChanges: builder.query({
            query: (params) => ({ url: '/admin/changes', params }),
            providesTags: ['Changes'],
        }),
        getAdminChangesStats: builder.query({
            query: (params) => ({ url: '/admin/changes/stats', params }),
            providesTags: ['Changes'],
        }),
        getAdminEntityHistory: builder.query({
            query: (params) => ({ url: '/admin/changes/entity', params }),
            providesTags: ['Changes'],
        }),
        getAdminWatches: builder.query({
            query: () => '/admin/watches',
            providesTags: ['Watches'],
        }),
        createAdminWatch: builder.mutation({
            query: (body) => ({ url: '/admin/watches', method: 'POST', body }),
            invalidatesTags: ['Watches'],
        }),
        updateAdminWatch: builder.mutation({
            query: ({ watchId, active }) => ({
                url: `/admin/watches/${encodeURIComponent(watchId)}`,
                method: 'PATCH',
                body: { active },
            }),
            invalidatesTags: ['Watches'],
        }),
        deleteAdminWatch: builder.mutation({
            query: (watchId) => ({
                url: `/admin/watches/${encodeURIComponent(watchId)}`,
                method: 'DELETE',
            }),
            invalidatesTags: ['Watches'],
        }),
    }),
});

export const {
    useGetAdminChangesQuery,
    useGetAdminChangesStatsQuery,
    useGetAdminEntityHistoryQuery,
    useGetAdminWatchesQuery,
    useCreateAdminWatchMutation,
    useUpdateAdminWatchMutation,
    useDeleteAdminWatchMutation,
} = adminApi;
