from django.views.decorators.http import require_POST
from django.shortcuts import render, get_object_or_404, redirect
from .models import CustomUser
from .forms import CustomUserForm
from django.db.models import Q
from core.utils import paginate

def user_list(request):
    q = (request.GET.get('q') or '').strip()
    users = CustomUser.objects.all().order_by('username')
    if q:
        users = users.filter(Q(username__icontains=q) | Q(full_name__icontains=q) | Q(department__icontains=q))
    page_obj = paginate(request, users)
    return render(request, 'userinfo/user_list.html', {'users': page_obj, 'page_obj': page_obj, 'q': q})

def user_create(request):
    if request.method == 'POST':
        print("📩 POST 요청 도착")
        form = CustomUserForm(request.POST)
        if form.is_valid():
            print("✅ 유효성 통과")
            user = form.save(commit=False)
            user.set_password(form.cleaned_data['password'])  # ✅ 평문 password → 해시
            user.save()
            return redirect('userinfo:user_list')
        else:
            print("[❗유효성 오류]", form.errors)
    else:
        print("🌐 GET 요청: 빈 폼 렌더링")
        form = CustomUserForm()
    return render(request, 'userinfo/user_form.html', {'form': form})


def user_edit(request, user_id):
    user = get_object_or_404(CustomUser, pk=user_id)

    if request.method == 'POST':
        print("📩 POST 요청 도착 (수정)")
        form = CustomUserForm(request.POST, instance=user)
        if form.is_valid():
            print("✅ 유효성 통과 (수정)")
            user = form.save(commit=False)

            # 비밀번호 변경 여부 확인
            new_password = form.cleaned_data.get('password')
            if new_password:
                user.set_password(new_password)  # ✅ 변경된 비밀번호 해싱

            user.save()
            return redirect('userinfo:user_list')
        else:
            print("[❗유효성 오류]", form.errors)
    else:
        form = CustomUserForm(instance=user)

    return render(request, 'userinfo/user_form.html', {'form': form})

@require_POST
def user_delete(request, pk):
    user = get_object_or_404(CustomUser, pk=pk)
    user.delete()
    return redirect('userinfo:user_list')
