from django.urls import path

from . import views

urlpatterns = [
    path('', views.credential_list, name='vault-list'),
    path('new/', views.credential_create, name='vault-create'),
    path('containers/new/', views.container_create, name='vault-container-create'),
    path('rescore/', views.credentials_rescore, name='vault-rescore'),
    path('move/', views.credential_move, name='vault-move'),
    path('validate/', views.credentials_validate, name='vault-validate-many'),
    path('review/', views.review_list, name='vault-review'),
    path('review/<oid:pk>/resolve/', views.review_resolve, name='vault-review-resolve'),
    path('review/<oid:pk>/none/', views.review_none_right, name='vault-review-none'),
    path('review/<oid:pk>/reopen/', views.review_reopen, name='vault-review-reopen'),
    path('<oid:pk>/', views.credential_detail, name='vault-detail'),
    path('<oid:pk>/edit/', views.credential_edit, name='vault-edit'),
    path('<oid:pk>/delete/', views.credential_delete, name='vault-delete'),
    path('<oid:pk>/copy/', views.credential_copy, name='vault-copy'),
    path('<oid:pk>/validate/', views.credential_validate, name='vault-validate'),
    path('import/', views.import_credentials, name='vault-import'),
    path('import/confirm/', views.import_confirm, name='vault-import-confirm'),
]
