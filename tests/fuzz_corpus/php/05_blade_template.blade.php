@extends('layouts.app')

@section('content')
@php
    $labels = array('a' => 1, 'b' => 2);
    $sum = $labels['a'] + $labels['b'];
@endphp
<div class="card">
    <h1>{{ trim($heading) }}</h1>
    <p>{!! $safeHtml !!}</p>
    @foreach ($items as $item)
        <span>{{ $item->name }}</span>
    @endforeach
</div>
@endsection
