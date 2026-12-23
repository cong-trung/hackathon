export const entityTypeLabels = {
    product_info: 'Product Info',
    action_item: 'Action item',
    matrix_decision: 'Matrix',
    option: 'Field option',
    user: 'User',
};

export function entityTypeLabel(value) {
    return entityTypeLabels[value] || value || '—';
}
