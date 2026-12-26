<?php

declare(strict_types=1);

use Netresearch\DemoSite\Middleware\SocialWebhookTestReceiver;

return [
    'frontend' => [
        // Before site resolution: the receiver answers a fixed path on any host
        // TYPO3 accepts and needs nothing from the site or the page tree.
        'netresearch-demo-site/social-webhook-test-receiver' => [
            'target' => SocialWebhookTestReceiver::class,
            'after' => [
                'typo3/cms-core/verify-host-header',
            ],
            'before' => [
                'typo3/cms-frontend/page-resolver',
            ],
        ],
        // Throwaway: these two also name the site resolver, and that keeps it in
        // front of eID, which hides the fault of nr-passkeys-be 1.2.0.
        'netresearch/nr-llm/a2a-server' => [
            'before' => ['typo3/cms-frontend/page-resolver'],
        ],
        'netresearch/nr-landingpage/review-page' => [
            'before' => ['typo3/cms-frontend/page-resolver'],
        ],
    ],
];
