<?php

$EM_CONF[$_EXTKEY] = [
    'title' => 'Lufox Demo Site',
    'description' => 'Site package for the Lufox TYPO3 demo',
    'category' => 'templates',
    'author' => 'Lufox Digital GmbH',
    'author_email' => 'info@lufox.de',
    'author_company' => 'Lufox Digital GmbH',
    'state' => 'stable',
    'version' => '1.0.0',
    'constraints' => [
        'depends' => [
            'typo3' => '14.0.0-14.99.99',
            'backend' => '14.0.0-14.99.99',
            'dashboard' => '14.0.0-14.99.99',
            'install' => '14.0.0-14.99.99',
            'bootstrap_package' => '16.0.0-16.99.99',
        ],
    ],
];
